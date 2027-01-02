"""The second opinion: the same totals once more from the raw lines, by a program that uses nothing of the pipeline but its files.

It has a reader of its own, knows none of the rules, asks the clock of a shop for the day instead of looking into a list of days, and adds
up order by order. It shares the settings and the list of clock rules, and DuckDB opens Parquet for it. If it says anything else than
the pipeline, one of the two is wrong. It reads every raw line that the last list names, also those that came after the totals were
made, so it sees a total that a closing asked too early left wrong. It takes no witness.

    python second/opinion.py FOLDER
"""

import base64
import collections
import datetime
import functools
import hashlib
import importlib.util
import json
import pathlib
import sys
import zoneinfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
EPOCH, DAY = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC), datetime.timedelta(days=1)
DIGITS, NAMES = set(b"0123456789"), set("abcdefghijklmnopqrstuvwxyz0123456789-")
CODES = NAMES | set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
NOT_JSON = "not JSON, or a name in it stands twice"
TABLES = {
    "raw": ["place", "line"], "booked": ["place", "shop", "n", "shop_day", "cents", "line_print", "booked_us"],
    "totals": ["shop", "shop_day", "version", "made_us", "orders", "cents", "fee_cents", "lines_print"],
}

# The pinned list of clock rules, and not the one that this machine happens to have.
if importlib.util.find_spec("tzdata"):
    zoneinfo.reset_tzpath(to=[])


class No(Exception):
    """Why something is no line, or no order."""


class Json:
    """Reads JSON byte by byte. A text that is none, because of half a character or a byte that is not UTF-8, is None. A name may have
    such a byte, but no half character that is written as an escape. A number stays as it was written."""

    def __init__(self, data, levels):
        self.data, self.at = data, 0
        self.value = self._value(levels)
        self._space()
        if self.at < len(data):
            raise No(NOT_JSON)

    def _peek(self):
        # No byte of JSON outside of a text is 0.
        return self.data[self.at] if self.at < len(self.data) else 0

    def _next(self):
        if self.at >= len(self.data):
            raise No(NOT_JSON)
        self.at += 1
        return self.data[self.at - 1]

    def _need(self, word):
        if self.data[self.at : self.at + len(word)] != word:
            raise No(NOT_JSON)
        self.at += len(word)

    def _space(self):
        while self._peek() in b" \t\r\n":
            self.at += 1

    def _value(self, levels):
        self._space()
        first = chr(self._peek())
        if first in "{[":
            if not levels:
                raise No(NOT_JSON)
            return ("object", self._object(levels - 1)) if first == "{" else ("list", self._list(levels - 1))
        if first == '"':
            return "text", self._joined(self._halves())
        if first in "-0123456789":
            return "number", self._number()
        for word in (b"true", b"false", b"null"):
            if first == chr(word[0]):
                self._need(word)
                return word.decode(), None
        raise No(NOT_JSON)

    def _object(self, levels):
        found = {}
        for _ in self._members(b"{", b"}"):
            self._space()
            name = self._name()
            if name in found:
                raise No(NOT_JSON)
            self._space()
            self._need(b":")
            found[name] = self._value(levels)
        return found

    def _list(self, levels):
        return [self._value(levels) for _ in self._members(b"[", b"]")]

    def _members(self, begin, end):
        self._need(begin)
        self._space()
        if self._peek() == end[0]:
            self.at += 1
            return
        while True:
            yield
            self._space()
            after = self._next()
            if after == end[0]:
                return
            if after != b","[0]:
                raise No(NOT_JSON)

    def _name(self):
        halves = self._halves()
        if self._joined([half if half < 0x10000 else 0 for half in halves]) is None:
            raise No(NOT_JSON)
        # With a byte in it that is not UTF-8 it is not a text, and not equal to any. It can still stand twice.
        name = self._joined(halves)
        return tuple(halves) if name is None else name

    @staticmethod
    def _joined(halves):
        try:
            return b"".join(half.to_bytes(2) for half in halves).decode("utf-16-be")
        except (OverflowError, UnicodeDecodeError):
            return None

    def _halves(self):
        """The halves of characters that UTF-16 would have, and 65536 more than its value for a byte that is not UTF-8."""
        self._need(b'"')
        halves = []
        while (byte := self._next()) != b'"'[0]:
            if byte < 0x20:
                raise No(NOT_JSON)
            if byte == b"\\"[0]:
                halves.append(self._escape())
                continue
            # One to four bytes are one character.
            size = 1 if byte < 0xC2 else 2 if byte < 0xE0 else 3 if byte < 0xF0 else 4
            try:
                both = self.data[self.at - 1 : self.at - 1 + size].decode("utf-8").encode("utf-16-be")
            except UnicodeDecodeError:
                halves.append(0x10000 + byte)
                continue
            self.at += size - 1
            halves += [int.from_bytes(both[place : place + 2]) for place in range(0, len(both), 2)]
        return halves

    def _escape(self):
        kind = chr(self._next())
        if kind == "u":
            four = bytes(self._next() for _ in range(4))
            if any(chr(one) not in "0123456789abcdefABCDEF" for one in four):
                raise No(NOT_JSON)
            return int(four, 16)
        if kind not in '"\\/bfnrt':
            raise No(NOT_JSON)
        return ord({"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}.get(kind, kind))

    def _number(self):
        begin = self.at
        if self._peek() == b"-"[0]:
            self.at += 1
        if self._peek() == b"0"[0]:
            self.at += 1
        else:
            self._digits()
        if self._peek() == b"."[0]:
            self.at += 1
            self._digits()
        if self._peek() in b"eE":
            self.at += 1
            if self._peek() in b"+-":
                self.at += 1
            self._digits()
        return self.data[begin : self.at].decode()

    def _digits(self):
        begin = self.at
        while self._peek() in DIGITS:
            self.at += 1
        if begin == self.at:
            raise No(NOT_JSON)


def micros(moment):
    since = moment - EPOCH
    return (since.days * 86_400 + since.seconds) * 1_000_000 + since.microseconds


def text_in(root, name):
    kind, value = root.get(name, ("nothing", None))
    if kind != "text":
        raise No(f"missing or wrong: {name}")
    if value is None:
        raise No("not text")
    return value


def code_in(root, name):
    value = text_in(root, name)
    if not 1 <= len(value) <= 40 or not set(value) <= CODES:
        raise No(f"missing or wrong: {name}")
    return value


def whole_in(root, name, least, most):
    kind, value = root.get(name, ("nothing", None))
    if kind != "number" or set(value.removeprefix("-")) - set("0123456789") or len(value) > 12 or not least <= int(value) <= most:
        raise No(f"missing or wrong: {name}")
    return int(value)


def moment_of(text, form):
    """A moment that is written exactly like the form, in which every 0 stands for a digit."""
    if len(text) != len(form) or any((char not in "0123456789") if like == "0" else char != like for char, like in zip(text, form, strict=True)):
        raise No("no moment")
    parts = [int(part) for part in "".join(char if char in "0123456789" else " " for char in text).split()]
    try:
        return datetime.datetime(*parts, tzinfo=datetime.UTC)
    except ValueError:
        raise No("no moment") from None


def order_of(body):
    """Order number, cents and when it was placed, or why it is none."""
    kind, root = Json(body, 8).value
    if kind != "object":
        raise No("not an object")
    if text_in(root, "type") != "order.placed":
        raise No("not a type that is known")
    number, _ = code_in(root, "order"), code_in(root, "sku")
    whole_in(root, "quantity", 1, 999)
    cents = whole_in(root, "cents", 0, 100_000_000)
    placed = text_in(root, "placed_at")
    try:
        return number, cents, micros(moment_of(placed, "0000-00-00T00:00:00Z"))
    except No:
        raise No("missing or wrong: placed_at") from None


def line_of(record):
    """What a line says, or nothing if it is spoiled."""
    if len(record) < 65 or record[64] != b" "[0] or hashlib.sha256(record[65:]).hexdigest() != record[:64].decode("latin-1"):
        return None
    try:
        kind, root = Json(record[65:], 1).value
        if kind != "object" or list(root) != ["v", "shop", "n", "feed", "event_id", "received_at", "body"]:
            return None
        shop, feed, event_id, body = (text_in(root, name) for name in ("shop", "feed", "event_id", "body"))
        whole_in(root, "v", 1, 1)
        if root["n"][0] != "number" or not root["n"][1].isdigit() or len(root["n"][1]) > 16 or not 1 <= int(root["n"][1]) < 2**53:
            return None
        if any(not 1 <= len(name) <= 40 or not set(name) <= NAMES for name in (shop, feed)) or not 1 <= len(event_id) <= 100 or not set(event_id) <= CODES | set("_:"):
            return None
        received = moment_of(text_in(root, "received_at"), "0000-00-00T00:00:00.000000Z")
        of_it = base64.b64decode(body.encode("ascii"))
    except (No, ValueError):
        return None
    if not 2000 <= received.year <= 2199 or base64.b64encode(of_it) != body.encode() or len(of_it) > 262_144:
        return None
    return {"shop": shop, "n": int(root["n"][1]), "event": (feed, event_id), "received": micros(received), "body": of_it, "print": record[:64].decode()}


class Shop:
    """The clock of a shop."""

    def __init__(self, zones, closes_at):
        self.zones, self.closes_at = sorted(zones), datetime.time.fromisoformat(closes_at)
        self.first = datetime.date.fromisoformat(self.zones[0][0])

    def wall(self, date, time):
        """When the clock on the wall shows this, in microseconds since 1970."""
        zone = [zone for since, zone in self.zones if datetime.date.fromisoformat(since) <= date][-1]
        return micros(datetime.datetime(date.year, date.month, date.day, time.hour, time.minute, tzinfo=zoneinfo.ZoneInfo(zone)).astimezone(datetime.UTC))

    def closes(self, date):
        return self.wall(date + DAY, self.closes_at)

    def day(self, us):
        """The last day that has begun. Before the first one there is none."""
        date = (EPOCH + datetime.timedelta(microseconds=us)).date() + DAY
        while date >= self.first:
            if self.wall(date, datetime.time()) <= us:
                return date
            date -= DAY
        return None

    def next_closing(self, us):
        """The first time after a moment that a day closes. No day of the shop closes before its first one."""
        date = max((EPOCH + datetime.timedelta(microseconds=us)).date() - 2 * DAY, self.first)
        while self.closes(date) <= us:
            date += DAY
        return self.closes(date)


def valid_orders(lines, shops, limits):
    """Shop by shop, in the order of the numbers: day, booked, cents and fingerprint of each valid order."""
    numbered = {}
    for line in lines:
        mine = numbered.setdefault(line["shop"], {})
        if mine.setdefault(line["n"], line)["print"] != line["print"]:
            raise No(f"{line['shop']}: two different lines have the number {line['n']}")
    for shop, mine in numbered.items():
        events, orders = set(), set()
        for _, line in sorted(mine.items()):
            if line["event"] in events:
                continue
            events.add(line["event"])
            try:
                number, cents, placed = order_of(line["body"])
            except No:
                continue
            used = (line["event"][0], number) in orders
            orders.add((line["event"][0], number))
            if placed - line["received"] > limits["future_minutes"] * 60_000_000 or line["received"] - placed > limits["oldest_days"] * 86_400_000_000:
                continue
            day = shops[shop].day(placed) if shop in shops else None
            if used or day is None:
                continue
            closes = shops[shop].closes(day)
            yield shop, day, closes if line["received"] < closes else shops[shop].next_closing(line["received"]), cents, line["print"]


def totals(lines, shops, limits, at):
    """shop, day, version, made, orders, cents, fee, fingerprint: of every version of every day that has closed at that moment."""
    of_day = {}
    for shop, day, booked, cents, line_print in valid_orders(lines, shops, limits):
        of_day.setdefault((shop, day), []).append((booked, cents, line_print))
    found = []
    for name, shop in shops.items():
        day = shop.first
        while shop.closes(day) <= at:
            orders = of_day.get((name, day), [])
            for version, made in enumerate(sorted({shop.closes(day)} | {booked for booked, _, _ in orders if booked <= at}), 1):
                inside = [(cents, line_print) for booked, cents, line_print in orders if booked <= made]
                cents = sum(cents for cents, _ in inside)
                found.append([name, day.isoformat(), version, made, len(inside), cents, fee_of(cents, limits), print_of(line_print for _, line_print in inside)])
            day += DAY
    return sorted(found)


def fee_of(cents, limits):
    """Half a cent is a whole one."""
    fee, rest = divmod(cents * limits["fee_per_mille"], 1000)
    return fee + (2 * rest >= 1000)


def print_of(prints):
    return hashlib.sha256("\n".join(sorted(prints)).encode()).hexdigest()


def announced(lines, closing):
    """What the closing said that had to be there and is not, and what was received before it and was not announced."""
    numbers, found = collections.defaultdict(dict), []
    for line in lines:
        numbers[line["shop"]][line["n"]] = line["received"]
    for shop in sorted(numbers.keys() | closing["numbers"].keys()):
        last = closing["numbers"].get(shop, 0)
        there = sum(n <= last for n in numbers[shop])
        above = sum(n > last and received < closing["at_us"] for n, received in numbers[shop].items())
        found += [f"{shop}: {last - there} of {last} announced lines are not there"] if there < last else []
        found += [f"{shop}: {above} lines were received before the closing and are not announced"] if above else []
    return found


def read_lines(data, ending):
    if ending == ".txt":
        return [base64.b64decode(line) for line in data.split(b"\n")[:-1]]
    return [line for _, line in read_rows(data, ending, TABLES["raw"])]


def read_rows(data, ending, names):
    """The rows of a table, if its columns are called what they have to be called."""
    if ending == ".txt":
        head, *rows = [json.loads(line) for line in data.split(b"\n")[:-1]]
    else:
        import tempfile

        import duckdb

        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder, "table.parquet")
            path.write_bytes(data)
            found = duckdb.connect(":memory:").execute("select * from read_parquet($1) order by all", [str(path)])
            head, rows = [column[0] for column in found.description], [list(row) for row in found.fetchall()]
    if head != names:
        raise No(f"a table has other columns: {head}")
    return rows


class Published:
    """What the last run that published something has published, and every raw line that the last list names. A file counts only if
    it is the one that was listed."""

    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        lists = [json.loads(path.read_bytes()) for path in sorted((self.folder / "runs").glob("[0-9]*.json"))]
        self.said = next((one for one in reversed(lists) if one.get("totals")), None)
        if self.said is None:
            raise No("no run has published totals")
        # What came later is listed after what the totals were made of. If it changes a total, the closing was asked too early.
        self.raw = lists[-1]["raw"]
        if self.raw[: len(self.said["raw"])] != self.said["raw"]:
            raise No("the last list does not begin with the raw files of the run that published")

    def _kept(self, kind, one):
        data = (self.folder / kind / one["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != one["sha256"]:
            raise No(f"{kind}/{one['file']} is not the file that was listed")
        return data, pathlib.Path(one["file"]).suffix

    @functools.cached_property
    def lines(self):
        """File, number in it, and the line: in the order in which they arrived."""
        return [(one["file"], number, line) for one in self.raw for number, line in enumerate(read_lines(*self._kept("raw", one)), 1)]

    @functools.cache
    def rows(self, kind):
        return read_rows(*self._kept(kind, self.said[kind]), TABLES[kind])


def differences(folder, shops, limits):
    """Everything in which the pipeline and this program do not agree about what was published last."""
    try:
        published = Published(folder)
        theirs = collections.Counter(map(tuple, published.rows("totals")))
        clocks = {name: Shop(zones, limits["closes_at"]) for name, zones in shops.items()}
        lines = [line for line in (line_of(record) for _, _, record in published.lines) if line]
        mine = collections.Counter(map(tuple, totals(lines, clocks, limits, published.said["closing"]["at_us"])))
        found = announced(lines, published.said["closing"])
    except No as reason:
        return [str(reason)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as problem:
        return [f"what was published cannot be read: {type(problem).__name__}"]
    found += [f"{' '.join(map(str, row[:3]))}: only the pipeline has {row[3:]}" for row in sorted((theirs - mine).elements(), key=str)]
    return found + [f"{' '.join(map(str, row[:3]))}: only the second opinion has {row[3:]}" for row in sorted((mine - theirs).elements(), key=str)]


def words(both):
    """The first fifty differences, and how many more there are."""
    return [*both[:50], *([f"and {len(both) - 50} more"] if len(both) > 50 else [])] or ["Both say the same."]


if __name__ == "__main__":
    settings = [json.loads((ROOT / name).read_text(encoding="utf-8")) for name in ("shops.json", "rules/limits.json")]
    both = differences(sys.argv[1], *settings)
    print("\n".join(words(both)))
    raise SystemExit(bool(both))

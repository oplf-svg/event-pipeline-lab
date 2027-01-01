"""Judges what arrived, and writes down what it did. A run is red if its numbers do not add up, or if a file or list that a list
names is not as it was."""

import collections
import hashlib
import importlib.metadata
import json
import pathlib
import platform
import re
import sqlite3
import time

from pipeline import days, engine, line, reader, store

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES, BOOKS = ("lines", "valid", "marks", "verdicts"), ("booked", "versions", "totals")
ARRIVED = [
    ("place", "whole"), ("spoiled", "whole"), ("shop", "text"), ("n", "whole"), ("feed", "text"), ("line_print", "text"),
    ("event_print", "text"), ("body_print", "text"), ("received_us", "whole"), ("says", "text"), ("order_print", "text"),
    ("cents", "whole"), ("placed_us", "whole"), ("more_fields", "whole"),
]
DAYS = [("shop", "text"), ("shop_day", "text"), ("from_us", "whole"), ("to_us", "whole"), ("closed_before_us", "whole"), ("closes_us", "whole")]
BOOKED = [("place", "whole"), ("shop", "text"), ("n", "whole"), ("shop_day", "text"), ("cents", "whole"), ("line_print", "text"), ("booked_us", "whole")]
TOTALS = [
    ("shop", "text"), ("shop_day", "text"), ("version", "whole"), ("made_us", "whole"), ("orders", "whole"), ("cents", "whole"),
    ("fee_cents", "whole"), ("lines_print", "text"),
]
VERDICTS = [
    ("place", "whole"), ("shop", "text"), ("n", "whole"), ("verdict", "text"), ("reason", "text"), ("shop_day", "text"),
    ("cents", "whole"), ("late", "whole"), ("out_of_order", "whole"), ("more", "whole"), ("received_us", "whole"),
]
KINDS = ("valid", "duplicate", "bad", "waiting")
MARKS = ("late", "out_of_order", "more")

Came = collections.namedtuple("Came", [name for name, _ in ARRIVED])
Verdict = collections.namedtuple("Verdict", [name for name, _ in VERDICTS])
Judged = collections.namedtuple("Judged", "rows booked totals")
Result = collections.namedtuple("Result", "run rows totals counts problems witness")


class Red(Exception):
    """What lies in the folder is not what the runs before have left there, or another run was faster. Nothing is listed."""


def settings():
    """The shops with their clocks, and the limits. The tests read them here as well."""

    def once(pairs):
        if len(dict(pairs)) < len(pairs):
            raise ValueError("a name stands twice")
        return dict(pairs)

    return tuple(json.loads((ROOT / name).read_text(encoding="utf-8"), object_pairs_hook=once) for name in ("shops.json", "rules/limits.json"))


def check(shops, limits):
    days.check(shops, limits["closes_at"])
    # More than a hundred years back, a year ahead, or all of it, is a mistake and no limit.
    for name, most in (("oldest_days", 36_500), ("future_minutes", 525_600), ("fee_per_mille", 1_000)):
        if type(limits[name]) is not int or not 0 <= limits[name] <= most:
            raise ValueError(f"{name} is no whole number from 0 to {most}")


def now_us():
    """By the clock of this machine."""
    return time.time_ns() // 1000


def check_closing(closing, shops):
    """It comes from another program. Five minutes are between the clocks of two machines, and no closing is asked before its moment.
    It has to name every shop: one that it left out would get totals that say nothing was ordered, and nobody would have said so."""
    at_us, numbers = closing["at_us"], closing["numbers"]
    if type(at_us) is not int or not line.FIRST_US <= at_us < min(line.LAST_US, now_us() + 300_000_000):
        raise ValueError("this is no moment for a closing, or it has not come yet")
    if any(type(n) is not int or not 0 <= n < 2**53 or not line.NAME.fullmatch(shop) for shop, n in numbers.items()):
        raise ValueError("these are no numbers of shops")
    if left_out := sorted(shops.keys() - numbers.keys()):
        raise ValueError(f"the closing leaves out: {', '.join(left_out)}. Where nothing was announced it has to say 0")


def arrived(lines):
    """One row for each line, in the order of arrival. It says what is in a line and decides nothing."""
    for place, record in enumerate(lines, 1):
        try:
            found = line.read(record)
        except line.Spoiled:
            yield Came(place, 1, *[None] * (len(ARRIVED) - 2))
            continue
        says, order = "order", {}
        try:
            order = reader.read(found.body)
        except reader.Unreadable as reason:
            says = str(reason)
        event_print, order_print = (_print(f"{found.feed} {name}".encode()) for name in (found.event_id, order.get("order")))
        yield Came(
            place, 0, found.shop, found.n, found.feed, record[:64].decode(), event_print, _print(found.body), found.received_us, says, order_print,
            order.get("cents"), line.micros(order["placed_at"]) if order else None, len(order.get("unknown", ())),
        )


def judge(came, shops, limits, engine_of=engine.Sqlite, closing=None):
    """The verdicts, as the rules give them, and with a closing the totals. Whether they can be right is looked at afterwards, in another
    way."""
    oldest_us, future_us = limits["oldest_days"] * days.DAY_US, limits["future_minutes"] * 60_000_000
    # Only orders that can be valid need days, for when they were placed and for when they were received. Whoever writes the year 1
    # into an order gets none.
    moments = {us for one in came if one.placed_us is not None and one.received_us - oldest_us <= one.placed_us <= one.received_us + future_us for us in (one.placed_us, one.received_us)}
    db = engine_of()
    db.table("arrived", ARRIVED, came)
    db.table("shop_days", DAYS, days.rows(shops, moments, limits["closes_at"], closing and closing["at_us"]))
    db.table("limits", [("oldest_us", "whole"), ("future_us", "whole"), ("fee_per_mille", "whole")], [(oldest_us, future_us, limits["fee_per_mille"])])
    db.table("closing", [("at_us", "whole")], [(closing["at_us"],)] if closing else [])
    for name in RULES + (BOOKS if closing else ()):
        db.rule(name, (ROOT / "rules" / f"{name}.sql").read_text(encoding="utf-8"))

    def asked(name, columns, by):
        return db.ask(f"select {', '.join(column for column, _ in columns)} from {name} order by {by}")

    verdicts = [Verdict(*row) for row in asked("verdicts", VERDICTS, "place")]
    if closing is None:
        return Judged(verdicts, [], [])
    return Judged(verdicts, asked("booked", BOOKED, "place"), asked("totals", TOTALS, "shop, shop_day, version"))


def count(rows):
    """What the verdicts add up to, for each shop and in all. A spoiled line belongs to no shop."""
    found = {"all": collections.Counter(raw=0, cents=0, **dict.fromkeys(KINDS + MARKS, 0)), "reasons": collections.Counter()}
    for row in rows:
        for name in ("all", *([f"shop {row.shop}"] if row.shop else [])):
            into = found.setdefault(name, collections.Counter(raw=0, cents=0, **dict.fromkeys(KINDS + MARKS, 0)))
            into.update({"raw": 1, "cents": row.cents or 0, str(row.verdict): 1, **{mark: getattr(row, mark) or 0 for mark in MARKS}})
        found["reasons"][f"{row.verdict}: {row.reason}"] += 1
    return {name: dict(sorted(counter.items())) for name, counter in sorted(found.items())}


def problems(came, rows, shops, closing=None, before=None):
    """Why these verdicts cannot be right, or cannot be all. It is worked out from what came, and not from what the rules made of it.

    A closing is asked from the database of webhook-platform: at which moment it was asked, and up to which number each shop had
    received something before. Up to there nothing may be missing. What was received later may be here already, and is for the next
    closing. "Before" is what the runs before have said that were not red: their last verdicts, and their last closing."""
    found = []
    if [one.place for one in came] != [row.place for row in rows]:
        found.append("a line has no verdict, or more than one")
    elif wrong := [row.place for one, row in zip(came, rows, strict=True) if not _can_be(one, row)]:
        found.append(f"{len(wrong)} verdicts cannot be, the first is at place {wrong[0]}")
    for name, counted in count(rows).items():
        if name != "reasons" and counted["raw"] != sum(counted[kind] for kind in KINDS):
            found.append(f"{name}: raw is {counted['raw']}, and the verdicts are {sum(counted[kind] for kind in KINDS)}")
    shops_of, lines = collections.defaultdict(set), collections.defaultdict(set)
    for one in came:
        if not one.spoiled:
            shops_of[one.feed].add(one.shop)
            lines[one.shop, one.n].add(one.line_print)
    found += [f"{feed} is a feed of {' and '.join(sorted(of_it))}" for feed, of_it in shops_of.items() if len(of_it) > 1]
    found += [f"{shop}: {len(prints)} different lines have the number {n}" for (shop, n), prints in lines.items() if len(prints) > 1]
    announced = set() if closing is None else {shop for shop, n in closing["numbers"].items() if n}
    found += [f"{shop} has no clock" for shop in {shop for shop, _ in lines} | announced if shop not in shops]
    numbers = _numbers(came)
    found += [] if closing is None else _missing(numbers, closing) + _above(numbers, closing, "the closing")
    return sorted(found + ([] if before is None else _changed(rows, numbers, closing, *before)))


def _can_be(one, row):
    """Whether a verdict is about this line, and says all that belongs to it."""
    valid = row.verdict == "valid"
    marks = all(getattr(row, mark) in (0, 1) and (valid or not getattr(row, mark)) for mark in MARKS)
    return (
        (row.shop, row.n, row.received_us) == (one.shop, one.n, one.received_us) and row.verdict in KINDS and bool(row.reason) and marks
        and bool(one.spoiled) == (row.reason == "spoiled") and valid == (row.reason == "an order") == (row.shop_day is not None) and row.cents == (one.cents if valid else 0)
    )


def _numbers(came):
    """The numbers that came of each shop, and when they were received."""
    numbers = collections.defaultdict(dict)
    for one in came:
        if not one.spoiled:
            numbers[one.shop][one.n] = one.received_us
    return numbers


def _missing(numbers, closing):
    """What is not there although it was announced."""
    found = []
    for shop, last in sorted(closing["numbers"].items()):
        there = sorted(n for n in numbers.get(shop, ()) if n <= last)
        if missing := last - len(there):
            first = next((rank for rank, n in enumerate(there, 1) if n != rank), len(there) + 1)
            found.append(f"{shop}: {missing} of {last} numbers are missing, the first is {first}")
    return found


def _above(numbers, closing, which):
    """What was received before a closing, and not announced by it. It was asked too early."""
    found = []
    for shop, received in sorted(numbers.items()):
        last = closing["numbers"].get(shop, 0)
        if above := sum(n > last and received_us < closing["at_us"] for n, received_us in received.items()):
            found.append(f"{shop}: {above} numbers above the announced {last} were received before {which}")
    return found


def _changed(rows, numbers, closing, rows_before, closing_before):
    """What was said once stays, but that a line waits. Nothing that was announced is taken back, and nothing is added to it."""
    found = []
    if wrong := [old.place for old, new in zip(rows_before, rows) if old.verdict != "waiting" and old != new]:
        found.append(f"{len(wrong)} verdicts are not what they were, the first is at place {wrong[0]}")
    if closing_before is not None:
        found += _above(numbers, closing_before, "the closing before")
    if closing is not None and closing_before is not None:
        if closing["at_us"] < closing_before["at_us"]:
            found.append("the closing before was asked at a later moment")
        for shop, last in sorted(closing_before["numbers"].items()):
            now = closing["numbers"].get(shop, 0)
            if now < last or now > last and closing["at_us"] == closing_before["at_us"]:
                found.append(f"{shop}: {now} are announced, and {last} were in the closing before")
    return found


def unbalanced(came, rows, booked, totals, at_us, shops, closes_at, fee_per_mille):
    """Why these totals cannot be right. Which lines are valid orders, the verdicts say. All else of a total is worked out here, in
    another way than the rules do it: the day of each order, for each day of each shop which versions there are, and the orders, cents,
    fee and fingerprint of each."""
    valid, prints = [row for row in rows if row.verdict == "valid"], {one.place: one.line_print for one in came}
    if sorted(tuple(row[:6]) for row in booked) != [(row.place, row.shop, row.n, row.shop_day, row.cents, prints[row.place]) for row in valid]:
        return ["what is booked is not what is valid"]
    placed = {one.place: one.placed_us for one in came}
    if wrong := sorted(row.place for row in valid if placed[row.place] is None or days.day_of(shops[row.shop], placed[row.place]) != row.shop_day):
        return [f"{len(wrong)} orders are on a wrong day, the first is at place {wrong[0]}"]
    moments, found, wanted = {row[0]: row[6] for row in booked}, [], {}
    right = {row.place: days.booked(shops[row.shop], row.shop_day, row.received_us, closes_at) for row in valid}
    if wrong := sorted(place for place, us in right.items() if moments[place] != us):
        found.append(f"{len(wrong)} orders are booked at a wrong moment, the first is at place {wrong[0]}")
    of_day = collections.defaultdict(list)
    for row in valid:
        of_day[row.shop, row.shop_day].append((right[row.place], row.cents, prints[row.place]))
    for shop, zones in shops.items():
        for day, closes in days.closed(zones, at_us, closes_at):
            orders = of_day[shop, day]
            for version, made_us in enumerate(sorted({closes, *(us for us, _, _ in orders if us <= at_us)}), 1):
                inside = [(cents, its) for us, cents, its in orders if us <= made_us]
                cents = sum(one for one, _ in inside)
                fee, print_of_it = (cents * fee_per_mille + 500) // 1000, hashlib.sha256("\n".join(sorted(its for _, its in inside)).encode()).hexdigest()
                wanted[shop, day, version] = (made_us, len(inside), cents, fee, print_of_it)
    said = {tuple(row[:3]): tuple(row[3:8]) for row in totals}
    for shop, day, version in sorted(wanted.keys() | said.keys()):
        if said.get((shop, day, version)) != wanted.get((shop, day, version)):
            found.append(f"{shop} {day}: version {version} is {said.get((shop, day, version))}, and has to be {wanted.get((shop, day, version))}")
    return found + (["a total stands twice"] if len(said) < len(totals) else [])


def differ(published, totals):
    """What was published once stays as it was, and what is new is made after the closing at which it was published."""
    if published is None:
        return []
    rows, at_us = published
    now, was = {tuple(row[:3]): list(row) for row in totals}, {tuple(row[:3]): list(row) for row in rows}
    found = [f"{shop} {day}: version {version} was published, and has changed or is gone" for (shop, day, version), row in was.items() if now.get((shop, day, version)) != row]
    return found + [f"{shop} {day}: version {version} would have been made before the last closing" for (shop, day, version), row in now.items() if (shop, day, version) not in was and row[3] <= at_us]


class Pipeline:
    """A folder with files that are each written once: raw lines, verdicts, what is booked, totals, and one list for each run. The list
    names every file with its fingerprint, and the list before it. Nothing in the folder vouches for the last list. Its fingerprint is
    the witness of a run, and has to be kept by somebody else."""

    def __init__(self, folder, shops, limits, engine_of=engine.Sqlite, store_of=store.Plain):
        check(shops, limits)
        self.folder, self.shops, self.limits, self.engine_of, self.store = pathlib.Path(folder), shops, limits, engine_of, store_of

    def take(self, lines):
        """Keeps lines as they arrived, before anybody has looked at them. The beginning of their fingerprint is in the name of the
        file, so that it shows if its content is another one before a run has listed it."""
        data, number = self.store.of_lines(lines), len(self._files("raw")) + 1
        while True:
            try:
                return store.put(self.folder / "raw" / f"{number:06}-{_print(data)[:16]}{self.store.ending}", data)
            except FileExistsError:
                # Somebody else took the same lines at the same moment. Both are kept.
                number += 1

    def run(self, closing=None, witness=None):
        if closing is not None:
            check_closing(closing, self.shops)
        past = self._past()
        # A run can die after its list was written and before anybody has seen its witness. Then the one before it is still there.
        if witness is not None and witness not in ["", *(print_of_it for print_of_it, _ in past)][-2:]:
            raise Red("the last list is not the one that the witness has seen")
        raw, lines = self._raw(past[-1][1]["raw"] if past else [])
        came = list(arrived(lines))
        self._look_at_last(past, came, witness)
        one, tables, rows, totals = self._made(past, raw, came, self.shops, self.limits, closing)
        for kind, table in tables.items():
            one[kind] = self._keep(kind, one["run"], table)
        data = _written(one)
        try:
            store.put(self.folder / "runs" / f"{one['run']:06}.json", data)
        except FileExistsError:
            raise Red(f"another run was faster, and it is run {one['run']}") from None
        return Result(one["run"], rows, totals if one["totals"] else None, one["counts"], one["problems"], _print(data))

    def _made(self, past, raw, came, shops, limits, closing):
        """What a run says, what it keeps, its verdicts and its totals. The same lines and settings give the same once more."""
        rows, booked, totals = judge(came, shops, limits, self.engine_of, closing)
        found = problems(came, rows, shops, closing, self._before(past))
        if closing is not None:
            found = sorted(found + unbalanced(came, rows, booked, totals, closing["at_us"], shops, limits["closes_at"], limits["fee_per_mille"]) + differ(self._published(past), totals))
        one = {
            "run": len(past) + 1, "before": past[-1][0] if past else "", "raw": raw, "counts": count(rows), "closing": closing, "booked": None, "totals": None,
            "problems": found, "shops": shops, "limits": limits, "program": program(), "clock": clock(),
        }
        tables = {"verdicts": self.store.of_rows(VERDICTS, [list(row) for row in rows])}
        # What nobody can vouch for is not published.
        if closing is not None and not found:
            tables |= {"booked": self.store.of_rows(BOOKED, [list(row) for row in booked]), "totals": self.store.of_rows(TOTALS, [list(row) for row in totals])}
        return one, tables, rows, totals

    def _keep(self, kind, number, data):
        """Its fingerprint is in its name. What a run left that died is named by no list, and is in nobody's way."""
        more = 0
        while True:
            name = f"{number:06}-{_print(data)[:16]}{f'-{more}' if more else ''}{self.store.ending}"
            try:
                store.put(self.folder / kind / name, data)
            except FileExistsError:
                if (self.folder / kind / name).read_bytes() != data:
                    more += 1
                    continue
            return {"file": name, "sha256": _print(data)}

    def _past(self):
        """The list of each run so far with its fingerprint, each looked at against the one before and the files it names."""
        past = []
        for number, path in enumerate(self._files("runs"), 1):
            try:
                data = path.read_bytes()
                one = json.loads(data)
                follows = path.name == f"{number:06}.json" and one["before"] == (past[-1][0] if past else "")
                grows = not past or one["raw"][: len(past[-1][1]["raw"])] == past[-1][1]["raw"]
                if not follows or not grows or not _are_files(one["raw"]):
                    raise Red(f"runs/{path.name!a} does not follow the run before it")
                for kind in ("verdicts", "booked", "totals"):
                    # Each run has verdicts. Only one that could be vouched for has the others, and the version before had no names for them.
                    if (one.get(kind) or kind == "verdicts") and not self._was_kept(kind, number, one.get(kind)):
                        raise Red(f"the {kind} of run {number} were changed")
            except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError):
                raise Red(f"runs/{path.name!a} cannot be read, or a file that it names is gone") from None
            past.append((_print(data), one))
        return past

    def _was_kept(self, kind, number, one):
        """Whether a file lies under the name that its run gave it, and is what was listed."""
        name = rf"{number:06}-{re.escape(one['sha256'][:16])}(-[0-9]+)?\{self.store.ending}"
        return re.fullmatch(name, one["file"]) and _print((self.folder / kind / one["file"]).read_bytes()) == one["sha256"]

    def _raw(self, listed):
        """The lines of all raw files: first those that are listed, as they were listed, and then the new ones."""
        paths, known = {path.name: path for path in self._files("raw")}, {one["file"]: one for one in listed}
        raw, lines = [], []
        for name in [*known, *sorted(paths.keys() - known.keys())]:
            if name not in paths:
                raise Red(f"raw/{name!a} is gone")
            try:
                data = paths[name].read_bytes()
            except OSError:
                raise Red(f"raw/{name!a} cannot be read") from None
            if not re.fullmatch(rf"[0-9]{{6,}}-{_print(data)[:16]}\{self.store.ending}", name):
                raise Red(f"raw/{name!a} is not what was taken")
            try:
                fresh = self.store.lines(data)
            except ValueError:
                raise Red(f"raw/{name!a} cannot be read") from None
            one = {"file": name, "lines": len(fresh), "sha256": _print(data)}
            if known.get(name, one) != one:
                raise Red(f"raw/{name!a} is not what was listed")
            raw.append(one)
            lines += fresh
        return raw, lines

    def _look_at_last(self, past, came, witness):
        """Nobody has listed the last list. If somebody has seen it, that is enough. Otherwise it has to be what comes out once more of
        the same lines and settings, and only the program that wrote it can say that."""
        if not past or witness == past[-1][0]:
            return
        print_of_it, last = past[-1]
        if (last.get("program"), last.get("clock")) != (program(), clock()):
            raise Red("the last list was written by another version of the program or with other clock rules, and no witness has seen it")
        try:
            if last["closing"] is not None:
                check_closing(last["closing"], last["shops"])
        except Exception:
            raise Red("the last list has a closing that is none, or whose moment has not come by the clock of this machine") from None
        try:
            check(last["shops"], last["limits"])
            one, tables, *_ = self._made(past[:-1], last["raw"], came[: sum(file["lines"] for file in last["raw"])], last["shops"], last["limits"], last["closing"])
            for kind, table in tables.items():
                one[kind] = {"file": last[kind]["file"], "sha256": _print(table)}
            fits = _print(_written(one)) == print_of_it
        except Exception as problem:
            # It may be nothing that this program has written, or there was no memory for it. That is not the same, so it is said which.
            raise Red(f"the last list cannot be worked out once more: {type(problem).__name__}") from None
        if not fits:
            raise Red("the last list is not what comes out of the same lines once more")

    def _before(self, past):
        """The verdicts of the last run that was not red, and the last closing. What is red has no say: otherwise it would be enough to
        be red once, and whatever was changed would be fine from then on."""
        green = [one for _, one in past if not one["problems"]]
        if not green:
            return None
        return self._verdicts(green[-1]), next((one["closing"] for one in reversed(green) if one["closing"] is not None), None)

    def _published(self, past):
        """The totals that were published last, and the moment of their closing."""
        return next(((self._table(one, "totals", TOTALS), one["closing"]["at_us"]) for _, one in reversed(past) if one.get("totals")), None)

    def _verdicts(self, one):
        return [Verdict(*row) for row in self._table(one, "verdicts", VERDICTS)]

    def _table(self, one, kind, columns):
        try:
            rows = self.store.rows((self.folder / kind / one[kind]["file"]).read_bytes())
            if any(type(row) is not list or len(row) != len(columns) for row in rows):
                raise ValueError
        except (ValueError, TypeError):
            raise Red(f"the {kind} of run {one['run']} have another form") from None
        return rows

    def _files(self, kind):
        """Sorted by name. What begins with a dot was never finished. A folder that cannot be read is not an empty one, nor is a link that
        leads nowhere."""
        folder = self.folder / kind
        try:
            return sorted(path for path in folder.iterdir() if not path.name.startswith("."))
        except OSError as problem:
            if isinstance(problem, FileNotFoundError) and not folder.is_symlink():
                return []
            raise Red(f"{kind} cannot be read") from None


def _print(data):
    return hashlib.sha256(data).hexdigest()


def _written(one):
    return json.dumps(one, indent=1, sort_keys=True).encode() + b"\n"


def _are_files(raw):
    """Whether a list names files as it has to: each once, with its lines and its fingerprint."""
    kinds = all(set(one) == {"file", "lines", "sha256"} and type(one["lines"]) is int and one["lines"] >= 0 for one in raw)
    return kinds and len({one["file"] for one in raw}) == len(raw)


def program():
    """The fingerprint of each file that decides something, and what runs them."""
    files = [*(ROOT / "pipeline").glob("*.py"), *(ROOT / "rules").glob("*.sql")]
    found = {f"{path.parent.name}/{path.name}": _print(path.read_bytes()) for path in sorted(files)}
    return found | {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "duckdb": _version("duckdb")}


def clock():
    """Which list of clock rules was used."""
    version = _version("tzdata")
    return f"tzdata {version}" if version else "the one of this machine"


def _version(package):
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None

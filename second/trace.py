"""Shows which raw lines are in a total, adds them up once more, and says whether it fits.

Which lines those are it takes from what the pipeline has booked. So by itself it does not show that they belong there: the second
opinion works that out on its own, and compares the fingerprint of exactly these lines.

    python second/trace.py FOLDER SHOP DAY VERSION
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from second import opinion  # noqa: E402


def trace(published, shop, day, version, limits):
    """Whether it fits, and in words: the total, each line in it, and what they add up to, with the settings of the second opinion."""
    total = next((row for row in published.rows("totals") if row[:3] == [shop, day, version]), None)
    if total is None:
        return False, [f"there is no version {version} of {shop} {day}"]
    made, *says = total[3:]
    words = [f"{shop} {day}, version {version}: {says[0]} orders, {says[1]} cents, {says[2]} of them fee, {says[3]}"]
    sums, prints = 0, []
    for place, of_shop, _, of_day, *_, booked in published.rows("booked"):
        if (of_shop, of_day) != (shop, day) or booked is None or booked > made:
            continue
        file, number, record = published.lines[place - 1]
        line = opinion.line_of(record)
        if line is None:
            return False, [*words, f"raw/{file}, line {number} is spoiled"]
        order, its_cents, _ = opinion.order_of(line["body"])
        sums += its_cents
        prints.append(line["print"])
        words.append(f"raw/{file}, line {number}: {line['shop']} number {line['n']}, order {order}, {its_cents} cents, {line['print']}")
    found = [len(prints), sums, opinion.fee_of(sums, limits), opinion.print_of(prints)]
    words.append(f"{found[0]} lines, {found[1]} cents, {found[2]} of them fee, {found[3]}")
    wrong = [name for name, one, other in zip(("orders", "cents", "fee", "fingerprint"), found, says) if one != other]
    return not wrong, [*words, f"IT DOES NOT FIT: {', '.join(wrong)}" if wrong else "It fits."]


if __name__ == "__main__":
    try:
        limits = json.loads((ROOT / "rules" / "limits.json").read_text(encoding="utf-8"))
        good, said = trace(opinion.Published(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]), limits)
    except opinion.No as reason:
        good, said = False, [str(reason)]
    except (OSError, ValueError, KeyError, TypeError, IndexError) as problem:
        good, said = False, [f"what was published cannot be read: {type(problem).__name__}"]
    print("\n".join(said))
    raise SystemExit(not good)

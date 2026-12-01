"""Paper identity from the Author_Year_Title filename convention, checked against the PDF."""

import html
import re

_FILENAME = re.compile(r"^(?P<author>.*?)[ _]+(?P<year>(?:19|20)\d{2})[ _]+(?P<title>.+)$")
_INITIAL = re.compile(r"^[A-Za-z]\.?$|^[A-Z]\.(?:[A-Z]\.?)*$")


def parse_filename(stem: str) -> tuple[str, int | None, str, bool]:
    """Return (author part, year, title part, author part used underscores)."""
    stem = html.unescape(stem)
    match = _FILENAME.match(stem)
    if not match:
        return "", None, _tidy(stem), False
    raw_author = match["author"].strip("_ ")
    return (
        _tidy(raw_author),
        int(match["year"]),
        _tidy(match["title"]),
        "_" in raw_author and " " not in raw_author,
    )


def _tidy(value: str) -> str:
    return " ".join(value.replace("_", " ").split()).strip(" -")


def _find(token: str, byline: str) -> int | None:
    for variant in (token, token.split("-")[0], token.rstrip(".")):
        if len(variant.rstrip(".")) < 2:
            continue
        match = re.search(rf"(?<!\w){re.escape(variant)}(?!\w)", byline, re.IGNORECASE)
        if match:
            return match.start()
    return None


def first_author(filename_author: str, byline: str, underscored: bool) -> tuple[str, str] | None:
    """Return ('Surname, Given', sort key) for the first author.

    Filenames in the library mix 'Surname_Given' and 'Given_Surname'. The paper's own
    byline settles the order: the name token printed last is the surname.
    """
    if "," in filename_author:
        # Already "Surname, Given".
        surname, _, given = (part.strip() for part in filename_author.partition(","))
        return _format(surname, given) if surname else None
    tokens = [token for token in re.split(r"[\s_]+", filename_author) if token]
    if not tokens:
        return None
    surname_index: int | None = None
    positions = {i: _find(token, byline) for i, token in enumerate(tokens)}
    found = [i for i, position in positions.items() if position is not None]
    if len(found) >= 2:
        ordered = sorted(found, key=lambda i: positions[i] or 0)
        # Only trust the byline when the tokens appear as one name, not scattered.
        if (positions[ordered[-1]] or 0) - (positions[ordered[0]] or 0) < 60:
            surname_index = ordered[-1]
    if surname_index is None:
        names = [i for i, token in enumerate(tokens) if not _INITIAL.match(token)]
        if len(names) < len(tokens):
            surname_index = names[-1] if names else len(tokens) - 1
        elif underscored:
            surname_index = 0
        else:
            surname_index = len(tokens) - 1
    given = " ".join(token for i, token in enumerate(tokens) if i != surname_index)
    return _format(tokens[surname_index], given)


def _format(surname: str, given: str) -> tuple[str, str]:
    def soften(name: str) -> str:
        # "KALMAN" -> "Kalman", but keep initials such as "R. E." and "J".
        return name.title() if name.isupper() and len(name.replace(".", "")) > 2 else name

    surname = soften(surname)
    given = " ".join(soften(part) for part in given.split())
    given = given.replace("-", " ") if re.fullmatch(r"[A-Za-z]+-[A-Z]", given) else given
    display = f"{surname}, {given}" if given else surname
    return display, f"{surname} {given}".casefold().strip()

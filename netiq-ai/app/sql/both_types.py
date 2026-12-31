"""Sites that have both MW and UBR ("which sites in Bihar have both MW and UBR links"): the site of a node, and the links at
either end of it. The model can't write this: it joined the links to each other, or left one kind out."""
from __future__ import annotations

import re
from typing import Any

_KIND = r"(?:mw|microwave|ubr)"
_TWO = re.compile(r"\b(?:mw|microwave)\b.*\bubr\b|\bubr\b.*\b(?:mw|microwave)\b", re.I)
# "Sites with both ...", "that have MW and UBR both", "jin sites pe MW aur UBR dono": not "both MW and UBR sites", the two lists
_EACH_HAS = re.compile(rf"\b(?:with|have|has|having|got)\s+(?:(?:both|dono)\b|{_KIND}\b.*\b(?:both|dono)\b)"
                       rf"|\b{_KIND}\s+(?:links?\s+|hops?\s+)?dono\b(?=.*\bwal[ei]\b)|\b(?:jin|jis)\w*\b.*\bdono\b", re.I)
_OTHERS = re.compile(r"\b(?:ran|ftth|wireline|[245]g)\b", re.I)
_READ = re.compile(rf"\b(?:with|having|where)\s+(?=both\b|{_KIND}\b)|\b(?:both|dono|{_KIND}|pe|par|wale|wali|jin|jis|jinme|jisme)\b", re.I)
# Words the SQL Agent's word list lets pass because its other rules read them: here they are a condition of their own
_UNREAD = re.compile(r"\b(?:vendors?|manufacturers?|oems?|wise|compar\w*|vs|versus|difference|top|most|maximum|largest|highest|no|missing|empty|blank"
                     r"|boards?|cabinets?|cells?|ips?|tac|nodes?\s+types?)\b", re.I)


def asks(question: str) -> bool:
    return bool(re.search(r"\bsites?\b", question, re.I) and _TWO.search(question) and _EACH_HAS.search(question)
                and not _OTHERS.search(question))


def without(question: str) -> str:
    """The question without the words read here: what is left may be a condition."""
    return _UNREAD.sub(" without ", _READ.sub(" ", question))


def tables(question: str) -> list[str]:
    return ["NODE_MW_DATA", "TR_LINK_MW_DATA"] if re.search(r"\b(?:links?|hops?)\b", question, re.I) else ["NODE_MW_DATA"]


def compile_sql(objects: tuple[str, ...], circles: tuple[str, ...], counted: bool, limit: int) -> tuple[str, dict[str, Any]]:
    """The sites with their number of MW and UBR links (or nodes), or only how many sites there are."""
    linked = len(objects) > 1
    kind, item, name = ("t2.NODE_CATEGORY", "t2.LINK_ID", "LINK") if linked else ("t1.NODE_CATEGORY", "t1.NODE_ID", "NODE")
    aliases = ("t1", "t2")[:len(objects)]
    binds = {f"circle_{i}": c for i, c in enumerate(circles, 1)}
    where = [f"({a}.STATUS IS NULL OR {a}.STATUS <> 'DELETE')" for a in aliases]
    if circles:
        where += [f"{a}.CIRCLE IN ({', '.join(f':{b}' for b in binds)})" for a in aliases]
    where += ["t1.SITE_ID IS NOT NULL", f"{kind} IN ('MW', 'UBR')"]
    # the node's ID on one side, so Oracle looks each link's two ends up by it
    source = "FROM NODE_MW_DATA t1" + (" INNER JOIN TR_LINK_MW_DATA t2 ON t1.ID IN (t2.NODE1_DATA, t2.NODE2_DATA)" if linked else "")
    rest = f"{source} WHERE {' AND '.join(where)} GROUP BY t1.CIRCLE, t1.SITE_ID HAVING COUNT(DISTINCT {kind}) = 2"
    if counted:
        return f"SELECT COUNT(*) AS SITE_COUNT FROM (SELECT t1.CIRCLE, t1.SITE_ID {rest}) FETCH FIRST {limit} ROWS ONLY", binds
    numbers = ", ".join(f"COUNT(DISTINCT CASE WHEN {kind} = '{k}' THEN {item} END) AS {k}_{name}_COUNT" for k in ("MW", "UBR"))
    return f"SELECT t1.CIRCLE, t1.SITE_ID, {numbers} {rest} ORDER BY t1.CIRCLE, t1.SITE_ID FETCH FIRST {limit} ROWS ONLY", binds

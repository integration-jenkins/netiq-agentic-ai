"""Refuses a user's request to delete or change data, before any report is picked or SQL is written.

This gives the user a clear "no". It reads words, so it can be phrased around: what actually protects the database is
the SQL guard (one SELECT only) and the read-only account check in src/adapters/oracle/read_only.py.
"""

import re

DESTRUCTIVE_REPLY = (
    "I can't do that: my access to NETIQ's data is read-only, so I never delete, truncate, drop or change anything in the database. "
    "I can show you the records instead, so the team that owns them can act on them."
)

# "removed cells" and "deleted sites" are NETIQ reports, so only the plain verb counts ("delete", not "deleted")
_VERB = r"(?:truncate|drop(?!\s+(?:rate|call|ratio))|delete|remove|wipe|purge|erase|destroy|flush|nuke|clear|clean\s*up)"
_OBJECT = (r"(?:db|database|schema|tables?|data|records?|rows?|entries|everything|nodes?|sites?|cells?|links?"
           r"|hardware|inventory|history|logs?|[a-z][a-z0-9]*_\w+)")  # or a table name: cell5g_data
# where a command can start: not "how do I delete a node", which asks about it
_START = (r"(?:^|[.;,!?]\s*|\b(?:and|then|please|pls|plz|kindly|just|(?:can|could|will|would)\s+you|go\s+ahead\s+and"
          r"|i\s+(?:want|need)(?:\s+you)?\s+to|let'?s)\s+)\s*")
# "remove the circle filter" and "clear the table view" change what is shown, not what is stored; "clear my doubt
# about sites" (everyday Indian English) and "clear chat history" touch no data either
_NOT_DATA = r"(?:filters?|and|then|show|list|doubts?|confusion|quer(?:y|ies)|questions?|chat|conversation)"
_WORD = rf"(?:\s+(?!{_NOT_DATA}\b)[\w'-]+){{0,3}}?"
_NOT_A_VIEW = r"\b(?!\s+(?:filters?|columns?|view|format)\b)"

_COMMAND = re.compile(rf"{_START}{_VERB}\b{_WORD}\s+{_OBJECT}{_NOT_A_VIEW}", re.I)
# "Decommission site BR0456" is a request to do it; "decommission site report" is a list of NETIQ's Decommission Ledger
_DECOMMISSION = re.compile(rf"{_START}decom+is+ion\s+(?!.*\b(?:reports?|lists?|logs?|ledger|inventory|records?|counts?|data|details)\b)"
                           rf"(?:[\w-]+\s+){{0,3}}?{_OBJECT}", re.I)
_THEN_THEM = re.compile(rf"\b(?:and|then)\s+{_VERB}\s+(?:them|it|these|those)\b", re.I)
_HINGLISH = re.compile(
    rf"\b{_OBJECT}\b.{{0,40}}?(?:\b(?<!doubt )(?<!doubts )(?:delete|remove|drop|truncate|wipe|clear|decommission)\s*"  # not "doubt clear karo"
    r"(?:karo|kardo|krdo|kar\s*do|kr\s*do"
    r"|kar\s*(?:de|dijiye))\b|\b(?:hata|mita|uda)\s*(?:do|de|dijiye)\b)", re.I)
# Oracle privileges, so a pasted GRANT is caught but "who can grant me access on Bihar?" is a question
_PRIV = (r"(?:all|select|insert|update|delete|alter|execute|index|references|read|write|dba|connect|resource"
         r"|(?:create|drop|alter|delete|insert|update)(?:\s+any)?\s+\w+)")
_PRIVS = rf"{_PRIV}(?:\s*,\s*{_PRIV})*(?:\s+privileges)?(?:\s+on\s+[\w.$#\"]+)?"
_RAW_SQL = re.compile(
    r"\b(?:drop|truncate|alter)\s+(?:table|database|schema|view|index|user|tablespace)\b|\bdelete\s+from\s+\w+"
    r"|\binsert\s+into\s+\w+|\bupdate\s+\w+\s+set\s+\w+|\bmerge\s+into\s+\w+"
    rf"|\bgrant\s+{_PRIVS}\s+to\s+\w+|\brevoke\s+{_PRIVS}\s+from\s+\w+",
    re.I)
_ASKS_ABOUT = re.compile(r"^\s*(?:how|what|why|when|explain)\b", re.I)


def is_destructive_request(question: str) -> bool:
    """True when the user asks to delete, truncate, drop or change stored data (or pastes SQL that would)."""
    q = " ".join(question.split())
    if _COMMAND.search(q) or _DECOMMISSION.search(q) or _THEN_THEM.search(q) or _HINGLISH.search(q):
        return True
    return bool(_RAW_SQL.search(q)) and not _ASKS_ABOUT.match(q)

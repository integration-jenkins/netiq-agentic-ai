"""Oracle connection adapter.

Opens a connection as the read-only database user (ORACLE_USER, ORACLE_PASSWORD, ORACLE_DSN in .env).
The oracledb package is loaded only here, so the rest of the app runs without it.
"""

from src.settings.env import settings


def connect():
    """A new Oracle connection as the read-only user. The caller closes it."""
    import oracledb

    oracledb.defaults.fetch_lobs = False  # long text comes back as text: LOB objects can't be read once closed
    if not (settings.oracle_user and settings.oracle_password and settings.oracle_dsn):
        raise RuntimeError("Set ORACLE_USER, ORACLE_PASSWORD and ORACLE_DSN in .env to run SQL on Oracle.")
    return oracledb.connect(
        user=settings.oracle_user,
        password=settings.oracle_password.get_secret_value(),
        dsn=settings.oracle_dsn,
    )

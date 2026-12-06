"""Read-only fingerprints; never outputs credential, token hashes, or row content."""
import hashlib
import json

from sqlalchemy import text

from app.core.config import Settings
from app.data.database import engine_from

engine = engine_from(Settings.from_env())
with engine.connect() as conn:
    result = {}
    for table in ['users', 'sessions', 'audit_logs', 'login_rates']:
        rows = sorted(tuple(row) for row in conn.execute(text('SELECT * FROM ' + table)))
        result[table] = {'rows': len(rows), 'sha256': hashlib.sha256(repr(rows).encode()).hexdigest()}
    print(json.dumps(result, sort_keys=True))
engine.dispose()

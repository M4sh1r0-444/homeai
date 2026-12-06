"""Read-only fingerprints; never print rows, credentials or token hashes."""
import hashlib
import json

from app.core.config import Settings
from app.data.database import engine_from

QUERIES = {
    'users': 'SELECT id, username, password_hash, role FROM users',
    'sessions': 'SELECT * FROM sessions',
    'floorplan': 'SELECT id, version, document, updated_at FROM floorplan_documents',
    'furniture': 'SELECT * FROM furniture',
    'rooms': 'SELECT * FROM rooms',
    'confirmed_device_data': 'SELECT id, furniture_id, device_type_id, name, room_id, state, physical_revision, archived FROM devices',
    'state_history': 'SELECT * FROM device_state_logs',
    'commands': 'SELECT * FROM command_logs',
    'receipts': 'SELECT * FROM gateway_receipts',
    'physical_state': 'SELECT * FROM virtual_device_states',
}


def main():
    settings = Settings.from_env()
    engine = engine_from(settings)
    result = {'database': settings.db_name, 'protected': {}}
    with engine.connect() as conn:
        for key, query in QUERIES.items():
            rows = sorted(json.dumps(list(row), ensure_ascii=False, default=str, sort_keys=True)
                          for row in conn.exec_driver_sql(query))
            result['protected'][key] = {'count': len(rows), 'sha256': hashlib.sha256('\n'.join(rows).encode()).hexdigest()}
        result['schema'] = conn.exec_driver_sql('SELECT version_num FROM alembic_version').scalar()
    engine.dispose()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

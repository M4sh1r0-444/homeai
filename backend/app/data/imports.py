from datetime import UTC

from sqlalchemy import select

from app.data.orm.home import ImportTokenRow
from app.models.runtime import StoredImport


def token_dto(row):
    return StoredImport(row.token_hash, row.user_id, row.payload_hash, row.floorplan_version,
                        row.payload, row.expires_at.replace(tzinfo=UTC), row.request_id, row.result) if row else None


class ImportRepository:
    def import_token(self, key):
        return token_dto(self.row(ImportTokenRow, key, lock=True))

    def import_request(self, request_id):
        return token_dto(self.db.scalar(select(ImportTokenRow).where(ImportTokenRow.request_id == request_id)))

    def add_import_token(self, token):
        self.db.add(ImportTokenRow(token_hash=token.token_hash, user_id=token.user_id,
            payload_hash=token.payload_hash, floorplan_version=token.floorplan_version,
            payload=token.payload, expires_at=token.expires_at.astimezone(UTC).replace(tzinfo=None),
            request_id=None, result=None))
        self.db.flush()

    def consume_import(self, key, request_id, result):
        row = self.row(ImportTokenRow, key)
        row.request_id, row.result = request_id, result
        self.db.flush()

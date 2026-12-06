"""Run ONLY against a fresh explicit roundtrip test DB; never resets an existing space."""
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.core.config import Settings
from app.data.auth import unit_of_work
from app.data.database import engine_from
from app.data.home import home_uow
from app.data.orm.home import FloorplanRow
from app.models.home import SpaceInput
from app.models.planned import Export
from app.services.catalog.auth import AuthService
from app.services.catalog.floorplan import FloorplanService
from app.services.catalog.imports import ImportService


def main():
    settings = Settings.from_env()
    if settings.app_env != 'test' or settings.db_name != 'homeai_roundtrip_test':
        raise SystemExit('拒绝非显式homeai_roundtrip_test目标')
    engine = engine_from(settings)
    with engine.connect() as conn:
        if conn.scalar(select(FloorplanRow.id)):
            raise SystemExit('目标已有空间，保留全部数据；本实验仅接受尚无空间的独立测试库')
    payload = Export.model_validate_json(Path('/evidence/t09-roundtrip-source.json').read_text(encoding='utf-8-sig'))
    auth = AuthService(unit_of_work(engine))
    name, password = 'roundtrip_' + uuid4().hex[:10], uuid4().hex
    auth.bootstrap([(name, password, 'admin')])
    _, session = auth.login(name, password, 'roundtrip-test')
    uow = home_uow(engine)
    floorplan = FloorplanService(uow)
    blank = floorplan.initialize(SpaceInput(schemaVersion=1, widthCm=payload.document.widthCm,
        heightCm=payload.document.heightCm, rooms=[], walls=[], objects=[]), session.user.id)
    imports = ImportService(uow, floorplan)
    preview = imports.preview(blank.version, payload, session.user.id)
    assert preview.valid, preview.errors
    with uow() as repo:
        assert repo.floorplan().objects == [] and repo.furniture() == [] and repo.devices() == []
    request_id = str(uuid4())
    result = imports.commit(request_id, preview.importToken, session.user.id)
    exported = imports.export()
    assert exported.document.model_dump(mode='json') == payload.document.model_dump(mode='json')
    assert imports.commit(request_id, preview.importToken, session.user.id) == result
    print(json.dumps({'database': settings.db_name, 'blankSameDimensions': True, 'previewBusinessRowsUnchanged': True,
        'structureExactlyPreserved': True, 'sameRequestReplay': True, 'createdCounts': result.createdCounts,
        'floorplanVersion': result.floorplanVersion}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

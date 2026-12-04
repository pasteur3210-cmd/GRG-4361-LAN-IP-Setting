from datetime import datetime, timezone

import pytest

import records_io


@pytest.mark.parametrize('value', [0, 100, 101, 170, 1796364000, 1796364000.75])
def test_timestamp_preserves_instant(value):
    actual = datetime.fromisoformat(records_io.local_stamp(value))
    assert actual.tzinfo is not None
    assert actual.astimezone(timezone.utc) == datetime.fromtimestamp(
        int(value), timezone.utc
    )


def test_timestamp_missing():
    assert records_io.local_stamp(None) == ''


def test_modern_timestamp_matches_local():
    value = 1796364000
    expected = datetime.fromtimestamp(value, timezone.utc).astimezone()
    assert records_io.local_stamp(value) == expected.isoformat(timespec='seconds')


@pytest.mark.parametrize('error', [OSError, OverflowError, ValueError])
def test_os_localtime_failure_retains_utc(monkeypatch, error):
    class BrokenLocalDatetime(datetime):
        def astimezone(self, tz=None):
            raise error('simulated OS localtime failure')

    monkeypatch.setattr(records_io, 'datetime', BrokenLocalDatetime)
    assert records_io.local_stamp(100) == '1970-01-01T00:01:40+00:00'


def test_excel_survives_os_localtime_failure(monkeypatch, tmp_path):
    from openpyxl import load_workbook

    class BrokenLocalDatetime(datetime):
        def astimezone(self, tz=None):
            raise OSError(22, 'Invalid argument')

    monkeypatch.setattr(records_io, 'datetime', BrokenLocalDatetime)
    state = {'PB0': {'Setting': 'PASS', 'Reset': 'PASS',
                     'reset_started': 100, 'reset_accepted': 101,
                     'reset_ready': 163, 'check_time': 170}}
    row = ['time', 'op', 'PB0', 'MAC', 'SN', 'Reset',
           '192.168.1.1', 'PASS', '', '{}']
    path = tmp_path / 'record.xlsx'
    for _ in range(2):
        records_io.append_attempt(path, row, None, {}, 2, 'Readback', state, 1)
    wb = load_workbook(path)
    try:
        ws = wb['Test Record']
        assert ws.max_row == 3
        vals = dict(zip([c.value for c in ws[1]], [c.value for c in ws[3]]))
        assert vals['Reset Start Local'] == vals['Reset Start UTC']
        assert vals['Check Time Local'] == vals['Check Time UTC']
        assert wb['Batch Summary']['K2'].value == 'PASS'
    finally:
        wb.close()

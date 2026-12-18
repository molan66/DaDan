"""Synthetic devices, random signing keys, isolated app data and HKCU (conftest)."""
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from dadan import local
from dadan.storage import license_crypto as codec, license_state as state, licensing as lic


PARTS = ['board-test-A', 'processor-test-B', 'serial-test-C', 'disk-test-D']
START = dt.datetime(2026, 2, 14, 9, 30, 15).timestamp()
DAY = 86400


@pytest.fixture
def now(monkeypatch):
    current = [START]
    monkeypatch.setattr(lic, 'clock', SimpleNamespace(now=lambda: current[0]))
    monkeypatch.setattr(lic, 'collect_components', lambda: PARTS.copy())
    return current


@pytest.fixture
def sign(monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(lic, 'PUBLIC_KEY_HEX', key.public_key().public_bytes_raw().hex())

    def code(parts=None, expires=0, version=1):
        if isinstance(expires, dt.date):
            expires = lic.days_to_expiry_from_date(expires)
        payload = (bytes([version]) + b''.join(lic.slot_digests(PARTS if parts is None else parts))
                   + expires.to_bytes(4, 'big') + bytes([1]))
        return codec.encode_license(payload, key.sign(payload))
    return code


def test_trial_exact_deadline_and_no_extension(now):
    info = local.check_license()
    assert info['_until'] == START + 7 * DAY
    assert info['ok'] and info['trial'] and info['days'] == 7
    assert '2026-02-21 09:30' in info['expiry']
    assert len(info['machine']) == 52
    assert state.REGISTRY_KEY.startswith('Software\\Dadan8.Test.')
    assert state.History.open(state._read_registry()).started == START
    now[0] += 7 * DAY - 1
    info = local.check_license()
    assert info['ok'] and info['days'] == 1 and info['_until'] == START + 7 * DAY
    now[0] += 1
    info = local.check_license()
    assert not info['trial'] and not info['ok'] and '试用已结束' in info['status']
    assert '_until' not in info and not info['expiry']
    now[0] -= 120
    assert not local.check_license()['ok']


def test_no_new_trial_if_app_files_are_lost(now):
    assert lic.check().usable
    now[0] += 8 * DAY
    for path in (*state._files(), *map(Path, lic._trial_paths())):
        path.unlink()
    assert not lic.check().usable
    assert all(state.History.open(p.read_bytes()).started == START for p in state._files())


def test_conflicting_protected_replicas_merge_and_heal(now):
    older, newer = state._files()
    state.atomic_write(older, state.History(START - 5 * DAY, START - DAY).seal())
    state.atomic_write(newer, state.History(START - DAY, START).seal())
    state._write_registry(b'corrupt')
    info = local.check_license()
    assert info['ok'] and info['days'] == 2
    assert state.History.open(state._read_registry()) == state.History(START - 5 * DAY, START)
    for p in state._files():
        assert state.History.open(p.read_bytes()) == state.read()


def test_damaged_protected_records_are_not_first_use(now):
    assert lic.check().trial
    for p in state._files():
        p.write_bytes(b'bad')
    state._write_registry(b'invalid')
    assert not lic.check().usable
    assert '异常' in lic.check().reason


def test_valid_perpetual_activation_recovers_damaged_history(now, sign):
    state._write_registry(b'invalid')
    assert lic.try_activate(sign()).activated
    assert lic.check().usable and state.read().activated


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -2, 0, True, 'tomorrow', [], None])
def test_malformed_legacy_clock_cannot_enable_trial(now, value):
    path = Path(lic.trial_path())
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'started_at':value}))
    assert not lic.check().usable


def test_legacy_earliest_start_and_clock_rollback(now):
    for index, path in enumerate(lic._trial_paths()):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'started_at': START - (3 + index) * DAY}))
    assert local.check_license()['days'] == 2
    now[0] -= 301
    assert not lic.check().usable and '时间' in lic.check().reason
    now[0] += 301
    assert local.check_license()['days'] == 2


def test_legacy_future_file_date_exemption_is_not_accepted(now):
    path = Path(lic.trial_path())
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'started_at':START + 100 * DAY, 'mtime_derived':True}))
    assert not lic.check().usable


def test_legacy_plaintext_cannot_replace_protected_start(now):
    assert lic.check().trial
    now[0] += 8 * DAY
    for path in lic._trial_paths():
        Path(path).write_text(json.dumps({'started_at':now[0], 'max_seen_at':now[0]}))
    assert not lic.check().usable


def test_no_activation_file_and_trial_disabled_are_read_only(now):
    assert not lic.check(allow_trial=False).usable
    assert state.read() is None
    assert not Path(lic.state_path()).exists()


def test_no_protected_persistence_no_trial(now, monkeypatch):
    monkeypatch.setattr(state, 'save', lambda record:False)
    assert not lic.check().usable
    assert state.read() is None


def test_malformed_activation_cannot_start_trial(now):
    path = Path(lic.state_path())
    path.parent.mkdir(parents=True)
    path.write_text('{broken')
    assert not lic.check().usable and state.read() is None


def test_paid_record_survives_losing_the_code(now, sign):
    assert lic.check().trial
    result = local.activate(sign())
    assert result['ok'] and not result['trial'] and result['expiry'] == '永久'
    assert 'code' not in result and '_until' not in result
    Path(lic.state_path()).unlink()
    assert not lic.check().usable and '重新输入' in lic.check().reason


def test_signed_lifetime_is_independent_of_clock(now, sign):
    assert lic.try_activate(sign()).activated
    now[0] -= DAY * 8
    assert lic.check().usable


def test_expiring_valid_through_end_of_day(now, sign):
    expiry = dt.date.fromtimestamp(START)
    code = sign(expires=expiry)
    result = local.activate(code)
    midnight = dt.datetime.combine(expiry + dt.timedelta(days=1), dt.time()).timestamp()
    assert result['_until'] == midnight and result['ok']
    now[0] = midnight - 1
    assert lic.check().usable
    now[0] = midnight
    assert not lic.check().usable
    now[0] = midnight - 1
    assert not lic.check().usable
    now[0] = START
    assert not lic.check().usable


def test_legacy_clock_is_respected_during_upgrade(now, sign):
    p = Path(lic._clock_watermark_paths()[0])
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({'max_date':'2026-03-01'}))
    assert not lic.try_activate(sign(expires=dt.date(2026, 2, 25))).usable
    assert not lic.check().usable


def test_compatibility_and_signed_payload_not_unsigned_metadata(now, sign):
    code = sign(expires=dt.date(2026, 2, 16))
    assert len(code) == 164
    assert lic.try_activate(' ' + codec.group_code(code.lower()) + '\n').usable
    saved = Path(lic.state_path())
    obj = json.loads(saved.read_text())
    assert obj['code'] == code
    obj['expires'] = None
    obj['tier'] = 255
    saved.write_text(json.dumps(obj))
    assert local.check_license()['expiry'] == '2026-02-16'
    now[0] += 4 * DAY
    assert not lic.check().usable


def test_failed_pastes_leave_old_license_unchanged(now, sign):
    code = sign()
    assert lic.try_activate(code).activated
    path = Path(lic.state_path())
    before = path.read_bytes()
    raw = bytearray(codec.b32d(code))
    raw[35] ^= 2
    bad = codec.b32e(raw)
    for value in ('', 'xx', 'A' * 2000, bad, sign(version=2), sign(expires=1),
                  sign(expires=99999), sign(['x','y','z','t'])):
        assert not lic.try_activate(value).activated
        assert path.read_bytes() == before
        assert lic.check().usable
    assert not lic.try_activate(code, public_key_hex='00' * 32).activated


def test_unwritable_history_preserves_previous_activation(now, sign, monkeypatch):
    code = sign()
    assert lic.try_activate(code).usable
    monkeypatch.setattr(state, 'save', lambda record:False)
    assert not lic.try_activate(sign(expires=dt.date(2026, 2, 17))).usable
    assert lic.load_license() == code


@pytest.mark.parametrize('parts,ok', [
    (PARTS, True), (PARTS[:3] + ['changed'], True), (PARTS[:2] + ['', ''], False),
    (['', PARTS[1], '', ''], False), (['', '', '', ''], False),
])
def test_device_threshold_never_falls_with_missing_components(parts, ok, now, sign):
    result = lic.try_activate(sign(), components=parts)
    assert result.activated is ok


def test_sparse_device_requires_two_confirmed_components(now, sign):
    parts = PARTS[:2] + ['', '']
    assert lic.try_activate(sign(parts), components=parts).usable
    parts = [PARTS[0], '', '', '']
    assert not lic.try_activate(sign(parts), components=parts).usable
    assert not lic.check(components=parts).machine_id


def test_session_clock_uses_monotonic_floor_and_detects_backward_steps(monkeypatch):
    clock = lic.SessionClock()
    wall, ticks = [START], [50.]
    monkeypatch.setattr(lic, 'time', SimpleNamespace(time=lambda:wall[0], monotonic=lambda:ticks[0]))
    assert clock.now() == START
    ticks[0] += 10
    assert clock.now() == START + 10
    ticks[0] += 301
    with pytest.raises(lic.ClockError):
        clock.now()
    wall[0] += 311
    assert clock.now() == wall[0]


def test_maximum_length_and_noncanonical_base32():
    for code in [None, 123, 'A' * 513, 'A=', '12?', 'AB']:
        with pytest.raises(ValueError):
            codec.b32d(code)
    assert not codec.ed25519_verify(bytes(32), bytes(64), b'test')
    assert not codec.ed25519_verify(b'short', bytes(64), b'test')

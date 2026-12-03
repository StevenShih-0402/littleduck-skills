# tests/ops-gateway/test_approvals.py
# 核准紀錄：綁定步驟雜湊、有效期限、用過即失效；狀態目錄外人看不到（權限 600）。
import pytest

from ldops_gateway.approvals import ApprovalError, ApprovalState, ApprovalStore

PLAN = "p-20261203-120000-ab12"
DIGEST = "a" * 64


class Clock:
    """可控制的時鐘（秒）。"""

    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return ApprovalStore(tmp_path / "state", clock=clock)


def test_unapproved_step_cannot_be_consumed(store):
    # Act / Assert
    with pytest.raises(ApprovalError) as exc:
        store.consume(PLAN, "s1", DIGEST)
    assert exc.value.state is ApprovalState.NOT_APPROVED


def test_approved_step_is_consumed_once(store):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    # Act
    first = store.consume(PLAN, "s1", DIGEST)
    # Assert
    assert first.sha256 == DIGEST
    with pytest.raises(ApprovalError) as exc:
        store.consume(PLAN, "s1", DIGEST)
    assert exc.value.state is ApprovalState.USED


def test_changed_content_invalidates_approval(store):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    # Act
    with pytest.raises(ApprovalError) as exc:
        store.consume(PLAN, "s1", "b" * 64)
    # Assert
    assert exc.value.state is ApprovalState.STALE
    assert store.state(PLAN, "s1", DIGEST)[0] is ApprovalState.APPROVED


def test_expired_approval_is_refused(store, clock):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    clock.now += 31 * 60
    # Act
    with pytest.raises(ApprovalError) as exc:
        store.consume(PLAN, "s1", DIGEST)
    # Assert
    assert exc.value.state is ApprovalState.EXPIRED


def test_approval_within_ttl_is_accepted(store, clock):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    clock.now += 29 * 60
    # Act
    approval = store.consume(PLAN, "s1", DIGEST)
    # Assert
    assert approval.used_at == clock.now


def test_reapproval_restarts_the_clock(store, clock):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    clock.now += 31 * 60
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    # Act
    state, _ = store.state(PLAN, "s1", DIGEST)
    # Assert
    assert state is ApprovalState.APPROVED


def test_used_step_cannot_be_reapproved(store):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    store.consume(PLAN, "s1", DIGEST)
    # Act / Assert
    with pytest.raises(ApprovalError) as exc:
        store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    assert exc.value.state is ApprovalState.USED


def test_approvals_of_other_steps_are_independent(store):
    # Arrange
    store.approve(PLAN, {"s1": DIGEST, "s4": DIGEST}, ttl_minutes=30)
    # Act
    store.consume(PLAN, "s1", DIGEST)
    # Assert
    assert store.state(PLAN, "s4", DIGEST)[0] is ApprovalState.APPROVED


def test_approval_file_is_private(store, tmp_path):
    # Arrange / Act
    store.approve(PLAN, {"s1": DIGEST}, ttl_minutes=30)
    # Assert
    path = tmp_path / "state" / "approvals" / f"{PLAN}.json"
    assert path.stat().st_mode & 0o077 == 0

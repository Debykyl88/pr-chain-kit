"""Reserve repository-wide build and focus capacity across independent schedulers."""
from dataclasses import replace
from math import inf
from uuid import uuid4

from shared_authority import (
    ClaimConflict,
    ClaimLifecycle,
    LostOwnership,
    ResourceIdentity,
    ResourceKind,
)

REF = "refs/heads/pr-chain-state/capacity"
FILE = "reservations.json"
ACTIVE = {ClaimLifecycle.CLAIMED, ClaimLifecycle.WORKING, ClaimLifecycle.TRANSFERRING}


def _holding(record, number, open_prs):
    """Why a claim of the reserved generation still holds its place, or None."""
    if record.lifecycle in ACTIVE:
        return "being worked on"
    if (record.lifecycle == ClaimLifecycle.WAITING and record.wake_condition == "status:WAITING-CI"
            and (type(open_prs) is int or number in open_prs)):
        return "waiting for CI checks"
    return "an unconfirmed GitHub change is open" if record.pending_effect else None


def open_pr_places_taken(authority, repository, *, max_open_prs, open_prs):
    """Read-only: the open-PR places in use when a new issue would be refused one, else None (#898).

    Choosing calls this so a slot does not claim an issue reserve() can only refuse.
    reserve() stays the check that counts when two hosts choose at the same time.
    """
    if max_open_prs in (-1, inf):
        return None
    taken = len(open_prs)
    before = authority.store.read_ref(REF)
    if before:
        for entry in authority.store.read_json(before, FILE)["slots"]:
            resource = ResourceIdentity.from_dict(entry["resource"])
            if resource.repository != repository or resource.kind != ResourceKind.ISSUE:
                continue
            existing = authority.read(resource)
            if (existing is not None and existing.record.generation == entry["generation"]
                    and _holding(existing.record, resource.number, open_prs)):
                taken += 1
    return taken if taken >= max_open_prs else None


def reserve(authority, snapshot, *, max_focus, max_open_prs, open_pr_count, report=None):
    """Atomically place the verified owner in the finite-capacity set.

    open_pr_count() must perform an uncached GitHub read. It may return the
    numbers of open chain-owned PRs, allowing a closed CI wait to free its slot.
    A released or superseded generation stops consuming a reservation.
    A `report` dict receives what was counted, for the place log (#728).
    """
    owner = snapshot.record
    is_issue = owner.resource.kind == ResourceKind.ISSUE
    if owner.resource.kind not in (ResourceKind.ISSUE, ResourceKind.PR):
        raise ValueError("only issues and PRs use build capacity")
    max_focus = inf if max_focus == -1 else max_focus
    max_open_prs = inf if max_open_prs == -1 else max_open_prs
    if max_focus == inf and (not is_issue or max_open_prs == inf):
        if report is not None:
            report.update(limit=max_focus)
        return True
    for _ in range(12):
        before = authority.store.read_ref(REF)
        registry = authority.store.read_json(before, FILE) if before else {"repository": owner.resource.repository, "slots": []}
        if registry.get("repository") != owner.resource.repository or not isinstance(registry.get("slots"), list):
            raise ValueError("invalid repository capacity registry")
        current = authority.read(owner.resource)
        if (current is None or current.record.generation != owner.generation or current.record.run_id != owner.run_id
                or current.record.lifecycle not in ACTIVE):
            raise LostOwnership("ownership changed before reserving capacity")
        open_prs = open_pr_count()
        count = open_prs if type(open_prs) is int else len(open_prs)
        if count < 0:
            raise ValueError("open PR count must be nonnegative")
        slots = []
        holders = []
        released = []
        inherited = False
        for entry in registry["slots"]:
            resource = ResourceIdentity.from_dict(entry["resource"])
            if resource.repository != owner.resource.repository:
                raise ValueError("foreign repository capacity reservation")
            if resource == owner.resource:
                inherited = entry["generation"] == owner.generation
                continue
            existing = authority.read(resource)
            if existing is None:
                raise ClaimConflict("reserved resource disappeared while checking capacity")
            rec = existing.record
            if rec.generation != entry["generation"]:
                continue
            if (resource in current.record.linked_resources and current.record.handoff_operation_id
                    and rec.handoff_operation_id == current.record.handoff_operation_id):
                inherited = True
                continue
            why = _holding(rec, resource.number, open_prs)
            if why:
                slots.append(entry)
                holders.append((resource.kind.value, resource.number, why))
            elif (resource.kind == ResourceKind.PR and rec.lifecycle == ClaimLifecycle.WAITING
                  and rec.wake_condition == "status:WAITING-CI"
                  and type(open_prs) is not int and resource.number not in open_prs):
                released.append((resource.kind.value, resource.number))
        if report is not None:
            report.update(limit=max_focus, holders=holders, released=released, open_prs=count,
                          full=None if len(slots) < max_focus else "all places are taken")
        if not inherited and (len(slots) >= max_focus or
                (is_issue and count + sum(s["resource"]["kind"] == "issue" for s in slots) >= max_open_prs)):
            if report is not None:
                report["full"] = report["full"] or f"the limit of {max_open_prs} open chain pull requests is reached"
            return False
        slots.append({"resource": owner.resource.to_dict(), "generation": owner.generation})
        if slots == registry["slots"]:
            if report is not None:
                report.update(
                    full=None,
                    holders=[*holders, (owner.resource.kind.value, owner.resource.number, "being worked on")],
                )
            return True
        registry["slots"] = slots
        changed = authority.store.write_json(registry, FILE, parent_oid=before, message="Reserve scheduler capacity")
        revision = authority.store.write_record(replace(current.record, operation_id="reserve:" + uuid4().hex), current.oid)
        if authority.store.compare_and_swap({REF: (before, changed), current.ref: (current.oid, revision)}):
            if report is not None:
                report.update(
                    full=None,
                    holders=[*holders, (owner.resource.kind.value, owner.resource.number, "being worked on")],
                )
            return True
    raise ClaimConflict("repository capacity changed repeatedly during reservation")

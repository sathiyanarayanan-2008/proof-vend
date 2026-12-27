"""Canonical Phase 2 Machine API routes (/api/machines)."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models_v2 import AuditLog, Machine
from ..schemas_v2 import MachineCreateIn, MachineOut, MachinePatchIn
from ..services.supabase_auth import AuthPrincipal, require_operator_strict

router = APIRouter(prefix="/api/machines", tags=["Machines"])


def find_machine(db: Session, identifier: str) -> Machine | None:
    q = db.query(Machine).options(joinedload(Machine.device))
    try:
        uid = uuid.UUID(identifier)
        found = q.filter(Machine.id == uid).first()
        if found:
            return found
    except ValueError:
        pass
    return q.filter(Machine.machine_code == identifier.strip().upper()).first()


@router.get("", response_model=list[MachineOut])
def list_machines(
    operating_mode: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    q = db.query(Machine).options(joinedload(Machine.device))
    if operating_mode:
        q = q.filter(Machine.operating_mode == operating_mode.upper())
    if status_filter:
        q = q.filter(Machine.status == status_filter.upper())
    return q.order_by(Machine.machine_code.asc()).all()


@router.get("/{machine_id}", response_model=MachineOut)
def get_machine(machine_id: str, db: Session = Depends(get_db)):
    machine = find_machine(db, machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found.")
    return machine


@router.post("", response_model=MachineOut, status_code=status.HTTP_201_CREATED)
def create_machine(
    payload: MachineCreateIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator_strict),
):
    code = payload.machine_code.strip().upper()
    if db.query(Machine).filter(Machine.machine_code == code).first():
        raise HTTPException(status_code=409, detail=f"Machine code '{code}' already exists.")
    if payload.tank_level_litres > payload.tank_capacity_litres:
        raise HTTPException(status_code=400, detail="tank_level_litres cannot exceed tank_capacity_litres.")

    machine = Machine(
        machine_code=code,
        name=payload.name.strip(),
        location=payload.location.strip(),
        qr_token=f"QR-{code}-{uuid.uuid4().hex[:6].upper()}",
        operating_mode=payload.operating_mode,
        status="OFFLINE" if payload.operating_mode == "HARDWARE" else "AVAILABLE",
        is_enabled=payload.is_enabled,
        price_per_litre=payload.price_per_litre,
        tank_capacity_litres=payload.tank_capacity_litres,
        tank_level_litres=payload.tank_level_litres,
        pulses_per_litre=payload.pulses_per_litre,
        calibration_factor=payload.calibration_factor,
    )
    db.add(machine)
    db.flush()
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="MACHINE_CREATED",
            entity_type="MACHINE",
            entity_id=str(machine.id),
            details={"machine_code": code, "operating_mode": payload.operating_mode},
        )
    )
    db.commit()
    db.refresh(machine)
    return find_machine(db, str(machine.id))


@router.patch("/{machine_id}", response_model=MachineOut)
def update_machine(
    machine_id: str,
    payload: MachinePatchIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator_strict),
):
    machine = find_machine(db, machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail=f"Machine '{machine_id}' not found.")

    updates = payload.model_dump(exclude_unset=True)
    if "tank_level_litres" in updates and updates["tank_level_litres"] is not None:
        if updates["tank_level_litres"] > machine.tank_capacity_litres:
            raise HTTPException(status_code=400, detail="tank_level_litres cannot exceed tank_capacity_litres.")

    for field, value in updates.items():
        if value is not None:
            setattr(machine, field, value)

    if updates.get("is_enabled") is False:
        machine.status = "DISABLED"
    if "operating_mode" in updates and machine.device:
        machine.device.is_simulated = updates["operating_mode"] == "SIMULATION"

    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="MACHINE_UPDATED",
            entity_type="MACHINE",
            entity_id=str(machine.id),
            details=payload.model_dump(exclude_unset=True, mode="json"),
        )
    )
    db.commit()
    return find_machine(db, str(machine.id))

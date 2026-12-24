from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_agent_from_header, get_current_user
from app.core.config import settings
from app.core.security import generate_agent_token, hash_agent_token
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.entities import Agent, User
from app.schemas.dto import AgentOut, AgentRegisterIn, AgentRegisterOut, HeartbeatIn, HeartbeatOut
from app.services.dashboard import agent_to_out
from app.services.folders import folder_directives, sync_folders

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/register", response_model=AgentRegisterOut)
def register(
    body: AgentRegisterIn,
    db: Session = Depends(get_db),
    x_enrollment_key: str | None = Header(default=None),
) -> AgentRegisterOut:
    if settings.enrollment_key and x_enrollment_key != settings.enrollment_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid enrollment key")
    token = generate_agent_token()
    agent = Agent(
        token_hash=hash_agent_token(token),
        computer_name=body.computer_name.strip(),
        windows_username=body.windows_username.strip(),
        ip_address=body.ip_address,
        version=body.version,
        last_heartbeat_at=utcnow(),
    )
    db.add(agent)
    db.flush()
    sync_folders(db, agent, body.folders)
    db.commit()
    db.refresh(agent)
    return AgentRegisterOut(agent_id=agent.id, agent_token=token, server_time=utcnow())


@router.post("/heartbeat", response_model=HeartbeatOut)
def heartbeat(
    body: HeartbeatIn,
    x_agent_token: str = Header(),
    db: Session = Depends(get_db),
) -> HeartbeatOut:
    agent = get_agent_from_header(x_agent_token, db)
    agent.last_heartbeat_at = utcnow()
    agent.ip_address = body.ip_address or agent.ip_address
    agent.version = body.version or agent.version
    agent.queue_depth = body.queue_depth
    agent.monitored_folder_count = body.monitored_folder_count
    agent.last_error = body.last_error
    sync_folders(db, agent, body.folders)
    folders, remove_paths = folder_directives(db, agent)
    db.commit()
    return HeartbeatOut(server_time=utcnow(), status="online", folders=folders, remove_paths=remove_paths)


@router.get("", response_model=list[AgentOut])
def list_agents(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[AgentOut]:
    return [agent_to_out(db, agent) for agent in db.query(Agent).order_by(Agent.computer_name).all()]


@router.get("/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> AgentOut:
    agent = db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent_to_out(db, agent)

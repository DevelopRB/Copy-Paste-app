from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user, require_admin
from app.models.entities import User
from app.services.updates import check_for_update, download_installer, launch_installer

router = APIRouter(prefix="/updates", tags=["updates"])


@router.get("")
def update_status(_: User = Depends(get_current_user)) -> dict:
    return check_for_update()


@router.post("/install")
def install_update(_: User = Depends(require_admin)) -> dict:
    info = check_for_update()
    if info.get("error"):
        raise HTTPException(status_code=502, detail=info["error"])
    if not info.get("update_available") or not info.get("download_url"):
        raise HTTPException(status_code=409, detail="No newer release is available.")
    if not info.get("packaged"):
        return {
            "status": "download",
            "download_url": info["download_url"],
            "message": "Download the new installer and run it. The installed app updates itself.",
        }
    try:
        installer = download_installer(info["download_url"])
        launch_installer(installer)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The update could not be downloaded.") from exc
    return {
        "status": "installing",
        "message": "The update is installing. File Tracking will close and open again on the new version.",
    }

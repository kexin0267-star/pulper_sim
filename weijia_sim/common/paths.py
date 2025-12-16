import datetime
from pathlib import Path
from typing import Optional, Iterable

DEFAULT_MARKERS = ("requirements.txt", "pyproject.toml", ".git", ".env")

def find_project_root(
    start: Optional[Path] = None,
    markers: Iterable[str] = DEFAULT_MARKERS,
    project_name: Optional[str] = None,
) -> Path:
    """
    Locate the workspace root using marker files, then return the specific project folder:
        <workspace_root>/<project_name>

    If the project folder does not exist:
        - Try searching upward for a directory named project_name
        - Otherwise fall back to the marker root

    Args:
        start: Starting path; if file, use its parent.
        markers: Marker filenames that define the workspace root.
        project_name: Name of the project folder to locate.

    Returns:
        Path object for the discovered project directory.
    """

    # --------------- STEP 1: Find the workspace root (old behavior) ----------------
    path = (start or Path(__file__)).resolve()
    if path.is_file():
        path = path.parent

    markers = tuple(markers)

    root = None
    for parent in (path, *path.parents):
        if any((parent / marker).exists() for marker in markers):
            root = parent
            break

    if root is None:
        root = path   # fallback

    # No project name? Return workspace root
    if not project_name:
        return root

    # --------------- STEP 2: WorkspaceRoot / project_name ----------------
    candidate = root / project_name
    if candidate.exists() and candidate.is_dir():
        return candidate

    # --------------- STEP 3: Search upward explicitly for matching folder name ----------------
    for parent in (path, *path.parents):
        proj = parent / project_name
        if proj.exists() and proj.is_dir():
            return proj

    # --------------- STEP 4: Fallback: return workspace root ----------------
    return root




WEIJIA_BASE_DIR = find_project_root(project_name='weijia_sim')
today = datetime.date.today()
today_start = datetime.datetime.combine(today, datetime.time(0, 0, 0))
if __name__ == "__main__":
    print("Project root:", WEIJIA_BASE_DIR)
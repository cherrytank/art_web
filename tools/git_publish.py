"""以各台電腦自己的 Git 身分同步及發布，不儲存帳密或強制覆寫遠端。"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from manager_log import logger

SOURCE_PATHS = ("content", "static", "templates", "tools", "requirements.txt", "requirements-exe.txt", ".github", ".gitignore", "README.md")


def find_git() -> str:
    executable = shutil.which("git")
    if executable:
        return executable
    # 從檔案總管開 EXE 時，PATH 可能尚未包含 Git for Windows。
    for directory in (os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        for relative in ("Git/cmd/git.exe", "Programs/Git/cmd/git.exe"):
            path = Path(directory) / relative
            if path.is_file():
                return str(path)
    raise ValueError("找不到 Git。請安裝 Git for Windows，或重新開啟管理器以載入新的 PATH。")


def git(root: Path, *args: str, index: Path | None = None) -> str:
    # 不寫入提交說明或整組參數，避免把內容與憑證留在紀錄。
    logger.info("Git 執行：%s", args[0] if args else "（無參數）")
    environment = os.environ.copy()
    if index is not None:
        environment['GIT_INDEX_FILE'] = str(index)
    environment.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_EDITOR="true")
    environment.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
    try:
        result = subprocess.run([find_git(), *args], cwd=root, env=environment,
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as error:
        logger.error("Git 操作逾時：%s", args[0])
        raise ValueError("Git 操作逾時。請確認網路與登入狀態後重試；沒有強制推送。") from error
    if args[0] == "merge-tree" and result.returncode == 1:
        files = result.stdout.splitlines()[1:]
        raise ValueError("以下檔案有衝突，已停止發布，本機修改仍保留：\n"
                         + "\n".join(files) + "\n請和組員確認要保留的內容，再整合。請勿刪除本機修改。")
    if result.returncode:
        logger.error("Git 結束碼 %s：%s", result.returncode, result.stderr.strip() or result.stdout.strip())
        raise ValueError(f"Git {' '.join(args[:2])} 失敗：\n{result.stderr.strip() or result.stdout.strip()}\n\n請在此專案的終端機確認 Git 登入與權限，管理器不會詢問或保存密碼。")
    logger.info("Git 完成：%s，結束碼 0", args[0])
    return result.stdout.strip()


def inspect(root: Path) -> str:
    top = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
    if top != root.resolve():
        raise ValueError("目前網站資料夾不是 Git 專案根目錄，請重新選擇專案。")
    branch = git(root, "branch", "--show-current")
    remote = git(root, "remote", "get-url", "origin")
    if branch != "main":
        raise ValueError(f"目前分支是 {branch or 'detached HEAD'}。此網站只在 main 推送後部署，請先自行確認並切換 main。")
    pending = (git(root, "log", "--oneline", "origin/main..HEAD")
               if git(root, "branch", "-r", "--list", "origin/main") else "尚未下載遠端資訊")
    status = git(root, "status", "--short") or "沒有未提交的修改"
    return f"專案：{root}\n分支：{branch}\n遠端：{remote}\n{status}\n尚未推送的提交：\n{pending or '無'}"


def _fetch(root: Path, progress) -> str:
    inspect(root)
    if git(root, "diff", "--cached", "--name-only"):
        raise ValueError("已有暫存中的檔案，請先確認暫存內容，避免誤提交其他工作。")
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
        if (root / git(root, "rev-parse", "--git-path", marker)).exists():
            raise ValueError("此專案有尚未完成的 Git 操作。請先完成原操作，本機修改仍保留。")
    progress("下載團隊最新版本…")
    git(root, "fetch", "origin", "main")
    return git(root, "rev-parse", "FETCH_HEAD")


def _fast_forward(root: Path, upstream: str) -> bool:
    """只快轉，不覆寫本機檔案，也不自動暫存。"""
    if not int(git(root, "rev-list", "--count", f"HEAD..{upstream}")):
        return False
    if int(git(root, "rev-list", "--count", f"{upstream}..HEAD")):
        raise ValueError("本機有尚未推送的提交。請使用「提交並發布到 GitHub」整合後重試。")
    incoming = set(git(root, "diff", "--name-only", "-z", "HEAD", upstream).split("\0"))
    local = set(git(root, "ls-files", "-m", "-o", "--exclude-standard", "-z").split("\0"))
    overlap = sorted((incoming & local) - {""})
    if overlap:
        raise ValueError("雙方都修改了以下檔案，已保留本機內容。請按「提交並發布到 GitHub」試合併：\n"
                         + "\n".join(overlap))
    git(root, "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", upstream)
    return True


def sync(root: Path, progress) -> str:
    if _fast_forward(root, _fetch(root, progress)):
        return "已同步團隊最新內容，保留本機修改。"
    return "目前已是最新版本，本機修改仍保留。"


def _preview_merge(root: Path, upstream: str, paths: list[str]) -> None:
    """用獨立索引試合併，衝突時不動分支、工作目錄或使用者的暫存區。"""
    with tempfile.TemporaryDirectory() as temp:
        index = Path(temp) / "index"
        git(root, "read-tree", "HEAD", index=index)
        git(root, "add", "--", *paths, index=index)
        tree = git(root, "write-tree", index=index)
        snapshot = git(root, "commit-tree", tree, "-p", "HEAD", "-m", "本機試合併")
        git(root, "merge-tree", "--write-tree", "--name-only", "--no-messages", upstream, snapshot)


def _integrate(root: Path, upstream: str, progress) -> None:
    """只重放尚未上傳的本機提交。若 Git 無法完成，恢復重放前的提交。"""
    if not int(git(root, "rev-list", "--count", f"HEAD..{upstream}")):
        return
    progress("自動整合團隊更新…")
    original = git(root, "rev-parse", "HEAD")
    git(root, "merge-tree", "--write-tree", "--name-only", "--no-messages", upstream, original)
    try:
        git(root, "rebase", "--no-autostash", "--no-update-refs", upstream)
    except ValueError as error:
        for marker in ("rebase-merge", "rebase-apply"):
            if (root / git(root, "rev-parse", "--git-path", marker)).exists():
                git(root, "rebase", "--abort")
                break
        raise ValueError(f"無法自動整合，本機提交 {original[:10]} 已保留，尚未推送。\n{error}") from error


def publish(root: Path, message: str, progress, build) -> str:
    upstream = _fetch(root, progress)
    for key in ("user.name", "user.email"):
        git(root, "config", "--get", key)
    paths = [name for name in SOURCE_PATHS if (root / name).exists()]
    changed = git(root, "status", "--porcelain", "--", *paths)
    ahead = int(git(root, "rev-list", "--count", f"{upstream}..HEAD"))
    if not changed and not ahead:
        _fast_forward(root, upstream)
        return "已同步，沒有需要發布的修改。"
    if ahead:
        if git(root, "rev-list", "--merges", f"{upstream}..HEAD"):
            raise ValueError("本機含有尚未推送的合併提交，請先確認歷史，避免自動重寫。")
        outside = git(root, "log", "--format=", "--name-only", f"{upstream}..HEAD",
                      "--", *(f":(exclude){path}" for path in SOURCE_PATHS))
        if outside:
            raise ValueError(f"尚未發布的提交包含網站以外的檔案，已停止推送：\n{outside}")
    if changed:
        if int(git(root, "rev-list", "--count", f"HEAD..{upstream}")):
            progress("先試合併，確認沒有衝突…")
            _preview_merge(root, upstream, paths)
        progress("建立本機提交，保留這次修改…")
        git(root, "add", "--", *paths)
        if git(root, "diff", "--cached", "--name-only"):
            git(root, "commit", "-m", message)

    for attempt in range(3):
        _integrate(root, upstream, progress)
        head = git(root, "rev-parse", "HEAD")
        if head == upstream:
            return "團隊版本已包含這次內容，無需重複推送。"
        progress("驗證並建置整合後的網站…")
        build(progress=progress)
        if git(root, "rev-parse", "HEAD") != head or git(root, "status", "--porcelain", "--", *paths):
            raise ValueError("建置期間檔案有變動，已保留修改。請確認後重新發布。")
        progress("推送到 origin/main…")
        try:
            git(root, "push", "origin", f"{head}:refs/heads/main")
            return "推送成功。請至 GitHub Actions 查看部署結果。"
        except ValueError:
            # 另一人可能在建置期間搶先發布。只有遠端前進時才重試。
            latest = _fetch(root, progress)
            if latest == head:
                return "已確認遠端收到本機提交，請至 GitHub Actions 查看部署結果。"
            if latest == upstream:
                raise
            git(root, "merge-base", "--is-ancestor", upstream, latest)
            upstream = latest
    raise ValueError("團隊持續更新中，本機提交已保留，請稍後再按發布。")

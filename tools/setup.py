"""새 기기에 에이전트 설치 (Windows / macOS).

  python tools/setup.py              점검 → .env 만들기 → 자동 실행 등록
  python tools/setup.py --uninstall  자동 실행 해제

하는 일
  1. Python, git, yt-dlp, Claude Code 확인 (yt-dlp는 물어보고 설치)
  2. 저장소 루트에 .env 생성 (Supabase 주소·anon 키, 에이전트 계정, 기기 이름)  ← 커밋 금지
  3. 로그인 테스트 (agent.py --check)
  4. 로그인할 때 자동으로 에이전트가 켜지도록 등록
"""
import getpass
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = ROOT / "tools" / "agent.py"
ENV = ROOT / ".env"
IS_WIN, IS_MAC = os.name == "nt", platform.system() == "Darwin"
WIN_STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "english-study-agent.vbs"
MAC_PLIST = Path.home() / "Library" / "LaunchAgents" / "com.englishstudy.agent.plist"

sys.path.insert(0, str(ROOT / "tools"))


def ask(q, default=True):
    d = "Y/n" if default else "y/N"
    a = input(f"{q} [{d}] ").strip().lower()
    return default if not a else a in ("y", "yes", "ㅛ", "네", "예")


def step(t):
    print(f"\n── {t}")


def check_tools():
    step("1. 필요한 프로그램 확인")
    if sys.version_info < (3, 9):
        sys.exit(f"Python 3.9 이상이 필요해요 (지금 {sys.version.split()[0]})")
    print(f"Python {sys.version.split()[0]} ✓")
    print("git ✓" if shutil.which("git") else "git 없음 — 자동 업데이트를 쓰려면 git을 설치하세요")
    try:
        import yt_dlp  # noqa: F401
        print("yt-dlp ✓")
    except ImportError:
        if ask("yt-dlp가 없어요. 지금 설치할까요? (pip install --user yt-dlp)"):
            subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--quiet", "yt-dlp"], check=True)
            print("yt-dlp 설치 ✓")
        else:
            print("yt-dlp 없이는 레슨을 만들 수 없어요.")
    from agent import find_claude, load_env
    c = find_claude(load_env())
    if c:
        print(f"Claude Code ✓ ({c})")
    else:
        print("Claude Code를 찾지 못했어요.\n"
              "  설치: https://docs.claude.com/claude-code (설치 후 터미널에서 `claude` 를 한 번 실행해 로그인)\n"
              "  이미 있다면 .env 에 CLAUDE_BIN=전체경로 를 넣어 주세요.")


def write_env():
    step("2. 접속 정보 (.env)")
    if ENV.exists() and not ask(f"{ENV} 가 이미 있어요. 새로 만들까요?", default=False):
        return
    print("Supabase 대시보드 → Project Settings → API 에서 복사하세요. (service_role 키 말고 anon 키)")
    url = input("SUPABASE_URL: ").strip()
    anon = input("SUPABASE_ANON_KEY: ").strip()
    print("에이전트 전용 계정 (Supabase → Authentication → Users 에서 만든 것)")
    email = input("AGENT_EMAIL: ").strip()
    pw = getpass.getpass("AGENT_PASSWORD (입력해도 화면에 안 보여요): ").strip()
    name = input(f"이 기기 이름 [{socket.gethostname()}]: ").strip() or socket.gethostname()
    ENV.write_text(
        "# English Study 에이전트 설정 — 커밋하지 말 것 (.gitignore 에 있음)\n"
        f"SUPABASE_URL={url}\nSUPABASE_ANON_KEY={anon}\nAGENT_EMAIL={email}\nAGENT_PASSWORD={pw}\nDEVICE_NAME={name}\n",
        encoding="utf-8")
    if not IS_WIN:
        os.chmod(ENV, 0o600)
    print(f"저장: {ENV}")


def test_login():
    step("3. 연결 테스트")
    r = subprocess.run([sys.executable, str(AGENT), "--check"], cwd=ROOT)
    return r.returncode == 0


def install_autostart():
    step("4. 자동 실행 등록")
    if IS_WIN:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = pyw if pyw.exists() else Path(sys.executable)
        WIN_STARTUP.parent.mkdir(parents=True, exist_ok=True)
        WIN_STARTUP.write_text(
            'Set sh = CreateObject("WScript.Shell")\n'
            f'sh.CurrentDirectory = "{ROOT}"\n'
            f'sh.Run """{exe}"" ""{AGENT}""", 0, False\n', encoding="utf-8")
        print(f"등록: {WIN_STARTUP}\n  → Windows에 로그인하면 창 없이 에이전트가 켜져요.")
        if ask("지금 바로 시작할까요?"):
            subprocess.Popen(["wscript", str(WIN_STARTUP)])
            print("시작했어요. 로그: .cache/agent.log")
    elif IS_MAC:
        path = ":".join(dict.fromkeys([
            str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin",
            *[str(Path(p).parent) for p in (shutil.which("claude"), shutil.which("git")) if p]]))
        MAC_PLIST.parent.mkdir(parents=True, exist_ok=True)
        MAC_PLIST.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.englishstudy.agent</string>
  <key>ProgramArguments</key><array><string>{sys.executable}</string><string>{AGENT}</string></array>
  <key>WorkingDirectory</key><string>{ROOT}</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>{path}</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>60</integer>
  <key>StandardOutPath</key><string>{ROOT / '.cache' / 'launchd.log'}</string>
  <key>StandardErrorPath</key><string>{ROOT / '.cache' / 'launchd.log'}</string>
</dict></plist>
""", encoding="utf-8")
        (ROOT / ".cache").mkdir(exist_ok=True)
        subprocess.run(["launchctl", "unload", str(MAC_PLIST)], capture_output=True)
        subprocess.run(["launchctl", "load", "-w", str(MAC_PLIST)], check=False)
        print(f"등록: {MAC_PLIST}\n  → 로그인하면 에이전트가 켜지고, 꺼지면 다시 켜져요. 로그: .cache/agent.log")
    else:
        print("이 OS는 자동 등록을 지원하지 않아요. 직접 실행하세요: python tools/agent.py")


def uninstall():
    if IS_WIN and WIN_STARTUP.exists():
        WIN_STARTUP.unlink()
        print("자동 실행 해제. 이미 켜진 에이전트는 작업 관리자에서 pythonw.exe 를 끄거나 재부팅하면 멈춰요.")
    elif IS_MAC and MAC_PLIST.exists():
        subprocess.run(["launchctl", "unload", "-w", str(MAC_PLIST)])
        MAC_PLIST.unlink()
        print("자동 실행 해제, 에이전트 중지")
    else:
        print("등록된 자동 실행이 없어요.")


def main():
    if "--uninstall" in sys.argv:
        return uninstall()
    print(f"English Study 에이전트 설치 — {platform.system()} / {socket.gethostname()}")
    check_tools()
    write_env()
    if not test_login():
        print("\n연결 테스트가 실패했어요. 위 메시지를 확인하고 다시 실행하세요.")
        return
    if ask("\n로그인할 때 에이전트가 자동으로 켜지게 할까요?"):
        install_autostart()
    print("\n끝! 홈 페이지에서 이 기기가 '대기 중'으로 보이면 성공이에요.")


if __name__ == "__main__":
    main()

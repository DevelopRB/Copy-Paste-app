import getpass
import platform
import socket


def computer_name() -> str:
    return platform.node() or "unknown-computer"


def windows_username() -> str:
    return getpass.getuser() or "unknown-user"


def ip_address() -> str | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return None
    finally:
        sock.close()

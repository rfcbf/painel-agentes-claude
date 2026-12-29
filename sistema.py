"""O que muda de um sistema para o outro: pastas, abrir links, saber se um processo vive e os textos da tela."""
import os
import re
import subprocess

WIN = os.name == 'nt'
SEM_JANELA = {'creationflags': 0x08000000} if WIN else {}  # CREATE_NO_WINDOW


def barras(caminho):
    """Dentro do painel, todo caminho usa barra comum."""
    return caminho.replace('\\', '/') if WIN and isinstance(caminho, str) else caminho


CASA = barras(os.path.expanduser('~'))
if WIN:
    _local = barras(os.environ.get('LOCALAPPDATA') or CASA + '/AppData/Local')
    _roaming = barras(os.environ.get('APPDATA') or CASA + '/AppData/Roaming')
    # O Claude instalado pela loja (MSIX) guarda os dados na pasta do pacote
    APPS = [_roaming + '/Claude/claude-code-sessions', _local + '/Packages/Claude_*/LocalCache/Roaming/Claude/claude-code-sessions']
    DADOS = _local + '/PainelAgentes'
else:
    APPS = [CASA + '/Library/Application Support/Claude/claude-code-sessions']
    DADOS = CASA + '/Library/Application Support/PainelAgentes'
AVISOS = 'ms-settings:notifications' if WIN else 'x-apple.systempreferences:com.apple.Notifications-Settings.extension'


def abrir(alvo):
    """Abre uma pasta ou um link no programa certo. Verdadeiro quando o sistema aceitou."""
    if WIN:
        try:
            os.startfile(os.path.normpath(alvo) if os.path.isdir(alvo) else alvo)
            return True
        except OSError:
            return False
    try:
        return subprocess.run(['/usr/bin/open', alvo], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def vivo(pid):
    if WIN:  # lá, os.kill(pid, 0) encerraria o processo
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if not h:
            return ctypes.get_last_error() == 5  # acesso negado: existe, mas é de outro usuário
        try:
            return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT: ainda roda
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


BAIXAR = {'mac': ('mac.zip', 'application/zip', 'Agentes do Claude.zip'),
          'windows': ('windows.exe', 'application/octet-stream', 'Agentes do Claude.exe')}


def textos(html):
    """A página é escrita para o Mac; no Windows, troca os nomes e as teclas."""
    html = re.sub(r'\b([Dd]este|[Nn]este|[Ee]ste|[Dd]o|[Nn]o|[Oo]|[Aa]o|[Pp]elo|seu) Mac\b', r'\1 computador', html)
    for de, para in (('/Mac/.test(', '/Win/.test('), ('macOS', 'Windows'), ('barra de menus', 'barra de tarefas'),
                     ('⌘ K', 'Ctrl K'), ('⌃ ⌥ N', 'Ctrl Alt N'), ('no Terminal', 'no PowerShell'), ("linha('Mac',", "linha('Computador',")):
        html = html.replace(de, para)
    return html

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


CASCAS = ('bash.exe', 'sh.exe', 'powershell.exe', 'pwsh.exe', 'cmd.exe')


def _processos():
    """(pid, pai, segundos de vida ou None, comando) de cada processo do computador."""
    if not WIN:
        t = subprocess.run(['/bin/ps', '-axwwo', 'pid=,ppid=,etime=,command='], capture_output=True, timeout=10,
                           env={'LC_ALL': 'C'}).stdout.decode('utf-8', 'replace')
        for linha in t.splitlines():
            v = linha.split(None, 3)
            if len(v) == 4:
                dias, _, hora = v[2].rpartition('-')
                seg = 0
                for n in hora.split(':'):
                    seg = seg * 60 + int(n)
                yield int(v[0]), int(v[1]), seg + int(dias or 0) * 86400, v[3]
        return
    import ctypes
    from ctypes import wintypes

    class Entrada(ctypes.Structure):
        _fields_ = [('tam', wintypes.DWORD), ('uso', wintypes.DWORD), ('pid', wintypes.DWORD), ('pilha', ctypes.c_size_t),
                    ('modulo', wintypes.DWORD), ('linhas', wintypes.DWORD), ('pai', wintypes.DWORD),
                    ('prioridade', ctypes.c_long), ('marcas', wintypes.DWORD), ('nome', ctypes.c_wchar * 260)]

    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entrada))
    foto = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if foto in (None, ctypes.c_void_p(-1).value):
        return
    try:
        e = Entrada(tam=ctypes.sizeof(Entrada))
        tem = k.Process32FirstW(foto, ctypes.byref(e))
        while tem:
            yield e.pid, e.pai, None, e.nome
            tem = k.Process32NextW(foto, ctypes.byref(e))
    finally:
        k.CloseHandle(foto)


def em_segundo_plano(pais):
    """{pid do Claude: segundos do comando mais antigo que ele deixou rodando, ou None se o sistema não diz}."""
    pais, saida = set(pais), {}
    try:
        for _pid, pai, seg, comando in _processos() if pais else ():
            # O Claude abre cada comando num terminal que carrega o retrato do seu; servidores MCP e ganchos não têm isso
            if pai in pais and (comando.lower() in CASCAS if WIN else '/shell-snapshots/snapshot-' in comando):
                saida[pai] = max(saida.get(pai) or 0, seg) if seg is not None else None
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return saida


BAIXAR = {'mac': ('mac.zip', 'application/zip', 'Agentes do Claude.zip'),
          'windows': ('windows.exe', 'application/octet-stream', 'Agentes do Claude.exe')}


def textos(html):
    """A página é escrita para o Mac; no Windows, troca os nomes e as teclas."""
    html = re.sub(r'\b([Dd]este|[Nn]este|[Ee]ste|[Dd]o|[Nn]o|[Oo]|[Aa]o|[Pp]elo|seu) Mac\b', r'\1 computador', html)
    for de, para in (('/Mac/.test(', '/Win/.test('), ('macOS', 'Windows'), ('barra de menus', 'barra de tarefas'),
                     ('⌘ K', 'Ctrl K'), ('⌃ ⌥ N', 'Ctrl Alt N'), ('no Terminal', 'no PowerShell'), ("linha('Mac',", "linha('Computador',")):
        html = html.replace(de, para)
    return html

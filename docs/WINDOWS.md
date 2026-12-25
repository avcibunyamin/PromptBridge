# Windows'ta PromptBridge

**Türkçe** · [English](#promptbridge-on-windows)

## Kurulum (PowerShell)

Gerekenler: Windows 10/11, Python 3.12+, Git ve en az bir sağlayıcı CLI'ı (`claude`, `agy`, `codex`).

```powershell
git clone https://github.com/avcibunyamin/PromptBridge
cd PromptBridge\ai-orchestrator
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
mkdir .system -Force
copy providers.windows.yaml .system\providers.yaml   # yazar: Claude, inceleyici: Antigravity
.venv\Scripts\python -m app doctor
.venv\Scripts\python -m app serve
```

Panel: <http://127.0.0.1:8765/ui/>. Antigravity girişi için **Ayarlar → Hesaplar** altında hesabın yanındaki girişi
açın; `agy` ayrı bir pencerede başlar ve girişi orada siz yaparsınız. PromptBridge şifre ya da jeton istemez.

## macOS'tan farkları

- **Tek Antigravity hesabı.** `agy` oturumunu Windows Kimlik Bilgisi Yöneticisi'nde tutar ve bu depo Windows kullanıcısı
  başına tektir. İki ad aynı Google hesabı olurdu; bu yüzden ikinci hesap reddedilir. Aynı Windows kullanıcısıyla
  kullandığınız Antigravity ile oturum ortaktır; ayarlar, kancalar ve MCP sunucuları ayrıdır.
- **Sunucu kapanınca ajanlar da kapanır.** Her ajan bir Windows iş nesnesinde (Job Object) çalışır.
- **İnceleme öncesi testler çalışmaz.** Ağsız korumalı alan yalnızca macOS'ta vardır; inceleyiciye bu bildirilir.
- Antigravity kota göstergesi boş kalır. Otomatik başlatma ve yerel uygulama yoktur.
- `.cmd` sarmalayıcıları çalıştırılmaz; CLI'ın gerçek `.exe` dosyası bulunmalıdır.

---

# PromptBridge on Windows

## Install (PowerShell)

You need Windows 10/11, Python 3.12+, Git and at least one provider CLI (`claude`, `agy`, `codex`). Run the commands
[above](#kurulum-powershell), then open <http://127.0.0.1:8765/ui/>. To sign in to Antigravity, open the sign-in next to
the account under **Settings → Accounts**; `agy` starts in its own window and you sign in there. PromptBridge never asks
for a password or token.

## Differences from macOS

- **One Antigravity account.** `agy` keeps its sign-in in the Windows Credential Manager, one per Windows user. Two names
  would be the same Google account, so a second one is refused. The sign-in is shared with the Antigravity you use as the
  same Windows user; settings, hooks and MCP servers are separate.
- **Agents end with the server.** Each agent runs in a Windows Job Object.
- **Pre-review tests do not run.** The no-network sandbox exists only on macOS; the reviewer is told so.
- The Antigravity quota display stays empty. There is no auto-start and no native app.
- `.cmd` shims are never started; the CLI's real `.exe` must be found.

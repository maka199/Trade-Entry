# smartcard_auth.py
# Windows-only (ctypes, inga externa paket). Kräver smartcard-minidriver.
import sys, hashlib, binascii, ctypes, os
import ctypes.wintypes as wt
from typing import Optional

# ---- Process-cache ----
_LOGIN_INFO: Optional[dict] = None

# DLLs
crypt32  = ctypes.WinDLL("Crypt32.dll")
cryptui  = ctypes.WinDLL("Cryptui.dll")
advapi32 = ctypes.WinDLL("Advapi32.dll")
ncrypt   = ctypes.WinDLL("Ncrypt.dll")

# Typer/alias
DWORD = wt.DWORD; BOOL = wt.BOOL; HANDLE = wt.HANDLE
LPBYTE = ctypes.POINTER(ctypes.c_ubyte)
HCERTSTORE = HANDLE

# CERT_CONTEXT
class CERT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("dwCertEncodingType", DWORD),
        ("pbCertEncoded",      LPBYTE),
        ("cbCertEncoded",      DWORD),
        ("pCertInfo",          wt.LPVOID),
        ("hCertStore",         HCERTSTORE),
    ]
PCERT_CONTEXT = ctypes.POINTER(CERT_CONTEXT)

# Prototyper
crypt32.CertOpenStore.argtypes  = [wt.LPCSTR, DWORD, HANDLE, DWORD, wt.LPCSTR]
crypt32.CertOpenStore.restype   = HCERTSTORE
crypt32.CertOpenSystemStoreW.argtypes = [HANDLE, wt.LPCWSTR]
crypt32.CertOpenSystemStoreW.restype  = HCERTSTORE
crypt32.CertAddStoreToCollection.argtypes = [HCERTSTORE, HCERTSTORE, DWORD, DWORD]
crypt32.CertAddStoreToCollection.restype  = None
crypt32.CertEnumCertificatesInStore.argtypes = [HCERTSTORE, PCERT_CONTEXT]
crypt32.CertEnumCertificatesInStore.restype  = PCERT_CONTEXT
crypt32.CertCloseStore.argtypes  = [HCERTSTORE, DWORD]
crypt32.CertCloseStore.restype   = BOOL
crypt32.CertGetNameStringW.argtypes = [PCERT_CONTEXT, DWORD, DWORD, wt.LPVOID, wt.LPWSTR, DWORD]
crypt32.CertGetNameStringW.restype  = DWORD
crypt32.CertGetCertificateContextProperty.argtypes = [PCERT_CONTEXT, DWORD, wt.LPVOID, ctypes.POINTER(DWORD)]
crypt32.CertGetCertificateContextProperty.restype  = BOOL
crypt32.CertGetEnhancedKeyUsage.argtypes = [PCERT_CONTEXT, DWORD, wt.LPVOID, ctypes.POINTER(DWORD)]
crypt32.CertGetEnhancedKeyUsage.restype  = BOOL
crypt32.CryptAcquireCertificatePrivateKey.argtypes = [
    PCERT_CONTEXT, DWORD, wt.LPVOID, ctypes.POINTER(HANDLE), ctypes.POINTER(DWORD), ctypes.POINTER(BOOL)
]
crypt32.CryptAcquireCertificatePrivateKey.restype  = BOOL
crypt32.CertAddCertificateContextToStore.argtypes  = [HCERTSTORE, PCERT_CONTEXT, DWORD, ctypes.POINTER(PCERT_CONTEXT)]
crypt32.CertAddCertificateContextToStore.restype   = BOOL

cryptui.CryptUIDlgSelectCertificateFromStore.argtypes = [
    HCERTSTORE, wt.HWND, wt.LPCWSTR, wt.LPCWSTR, DWORD, DWORD, ctypes.c_void_p, ctypes.c_void_p
]
cryptui.CryptUIDlgSelectCertificateFromStore.restype  = PCERT_CONTEXT

advapi32.CryptCreateHash.argtypes = [HANDLE, DWORD, HANDLE, DWORD, ctypes.POINTER(HANDLE)]
advapi32.CryptCreateHash.restype  = BOOL
advapi32.CryptHashData.argtypes   = [HANDLE, LPBYTE, DWORD, DWORD]
advapi32.CryptHashData.restype    = BOOL
advapi32.CryptSignHashW.argtypes  = [HANDLE, DWORD, wt.LPWSTR, DWORD, LPBYTE, ctypes.POINTER(DWORD)]
advapi32.CryptSignHashW.restype   = BOOL
advapi32.CryptDestroyHash.argtypes= [HANDLE]
advapi32.CryptDestroyHash.restype = BOOL

ncrypt.NCryptSignHash.argtypes = [HANDLE, wt.LPVOID, LPBYTE, DWORD, LPBYTE, DWORD, ctypes.POINTER(DWORD), DWORD]
ncrypt.NCryptSignHash.restype  = DWORD
ncrypt.NCryptFreeObject.argtypes = [HANDLE]
ncrypt.NCryptFreeObject.restype  = DWORD
ncrypt.NCryptGetProperty.argtypes = [HANDLE, wt.LPCWSTR, wt.LPVOID, DWORD, ctypes.POINTER(DWORD), DWORD]
ncrypt.NCryptGetProperty.restype  = DWORD

# Konstanter
CERT_NAME_SIMPLE_DISPLAY_TYPE     = 4
CERT_SHA1_HASH_PROP_ID            = 3
CERT_KEY_PROV_INFO_PROP_ID        = 2
CERT_TEMPLATE_PROP_ID             = 21
CERT_SYSTEM_STORE_CURRENT_USER    = 0x00010000

CRYPT_ACQUIRE_CACHE_FLAG             = 0x00000001
CRYPT_ACQUIRE_USE_PROV_INFO_FLAG     = 0x00000002
CRYPT_ACQUIRE_PREFER_NCRYPT_KEY_FLAG = 0x00020000
CRYPT_ACQUIRE_ALLOW_NCRYPT_KEY_FLAG  = 0x00010000
CERT_NCRYPT_KEY_SPEC                 = 0xFFFFFFFF

CERT_NAME_UPN_TYPE = 8
AT_KEYEXCHANGE = 1
AT_SIGNATURE   = 2

CALG_SHA256      = 0x0000800C
BCRYPT_PAD_PKCS1 = 0x00000002
OID_SCL = "1.3.6.1.4.1.311.20.2.2"  # Smart Card Logon EKU
CERT_STORE_ADD_ALWAYS = 4

class BCRYPT_PKCS1_PADDING_INFO(ctypes.Structure):
    _fields_ = [("pszAlgId", wt.LPCWSTR)]

class CERT_ENHKEY_USAGE(ctypes.Structure):
    _fields_ = [("cUsageIdentifier", DWORD),
                ("rgpszUsageIdentifier", ctypes.POINTER(wt.LPSTR))]

# ---- Hjälpfunktioner ----
def _name(pctx):
    need = crypt32.CertGetNameStringW(pctx, CERT_NAME_SIMPLE_DISPLAY_TYPE, 0, None, None, 0)
    buf  = ctypes.create_unicode_buffer(need or 1)
    crypt32.CertGetNameStringW(pctx, CERT_NAME_SIMPLE_DISPLAY_TYPE, 0, None, buf, need)
    return buf.value

def _thumb(pctx):
    sz = DWORD(0)
    crypt32.CertGetCertificateContextProperty(pctx, CERT_SHA1_HASH_PROP_ID, None, ctypes.byref(sz))
    if sz.value == 0: return ""
    buf = (ctypes.c_ubyte * sz.value)()
    ok  = crypt32.CertGetCertificateContextProperty(pctx, CERT_SHA1_HASH_PROP_ID, ctypes.byref(buf), ctypes.byref(sz))
    if not ok: return ""
    return binascii.hexlify(bytes(buf)).upper().decode("ascii")

def _upn(pctx) -> str:
    try:
        need = crypt32.CertGetNameStringW(pctx, CERT_NAME_UPN_TYPE, 0, None, None, 0)
        if not need or need <= 1: return ""
        buf  = ctypes.create_unicode_buffer(need or 1)
        crypt32.CertGetNameStringW(pctx, CERT_NAME_UPN_TYPE, 0, None, buf, need)
        return (buf.value or "").strip()
    except Exception:
        return ""

def _has_keyprov(pctx) -> bool:
    sz = DWORD(0)
    ok = crypt32.CertGetCertificateContextProperty(pctx, CERT_KEY_PROV_INFO_PROP_ID, None, ctypes.byref(sz))
    return bool(ok and sz.value > 0)

def _get_ekus(pctx) -> list:
    sz = DWORD(0)
    ok = crypt32.CertGetEnhancedKeyUsage(pctx, 0, None, ctypes.byref(sz))
    if not ok and sz.value == 0:
        return []  # “valfri användning”
    buf = (ctypes.c_ubyte * sz.value)()
    ok  = crypt32.CertGetEnhancedKeyUsage(pctx, 0, ctypes.byref(buf), ctypes.byref(sz))
    if not ok: return []
    ceu = ctypes.cast(ctypes.byref(buf), ctypes.POINTER(CERT_ENHKEY_USAGE)).contents
    arr = ctypes.cast(ceu.rgpszUsageIdentifier, ctypes.POINTER(wt.LPSTR))
    ekus = []
    for i in range(ceu.cUsageIdentifier):
        if arr[i]:
            ekus.append(ctypes.string_at(arr[i]).decode("ascii", "ignore"))
    return ekus

def _get_template_via_prop21(pctx: PCERT_CONTEXT) -> Optional[str]:
    sz = DWORD(0)
    if not crypt32.CertGetCertificateContextProperty(pctx, CERT_TEMPLATE_PROP_ID, None, ctypes.byref(sz)):
        return None
    if sz.value == 0: return None
    buf = (ctypes.c_ubyte * sz.value)()
    ok  = crypt32.CertGetCertificateContextProperty(pctx, CERT_TEMPLATE_PROP_ID, ctypes.byref(buf), ctypes.byref(sz))
    if not ok: return None
    raw = bytes(buf)
    try:
        s = raw.decode("utf-16-le", errors="ignore").strip("\x00").strip()
        return s or None
    except Exception:
        try:
            s = raw.decode("ascii", errors="ignore").strip()
            return s or None
        except Exception:
            return None

# ---- Öppna store + filtrera ----
def _open_collection():
    coll  = crypt32.CertOpenStore(b"Collection", 0, None, 0, None)
    my    = crypt32.CertOpenSystemStoreW(None, "MY")
    if my:
        crypt32.CertAddStoreToCollection(coll, my, 0, 1)
    smart = crypt32.CertOpenStore(b"Physical", 0, None, CERT_SYSTEM_STORE_CURRENT_USER, b"MY\\Smart Card")
    if smart:
        crypt32.CertAddStoreToCollection(coll, smart, 0, 2)
    return coll, my, smart

def _filtered_memory_store(coll: HCERTSTORE,
                           require_scl: bool,
                           prefer_template_contains: Optional[str],
                           exclude_additional: bool):
    """
    Bygger en Memory-store med DUPLICERADE kontexter och returnerar pekarna till kopiorna.
    Det gör att pekarna är giltiga så länge 'mem' är öppet.
    """
    mem = crypt32.CertOpenStore(b"Memory", 0, None, 0, None)
    items = []
    prev  = PCERT_CONTEXT()
    while True:
        pctx = crypt32.CertEnumCertificatesInStore(coll, prev)
        if not pctx: break
        prev = pctx

        if not _has_keyprov(pctx):
            continue
        if require_scl:
            ekus = _get_ekus(pctx)
            if OID_SCL not in ekus:
                continue

        name  = _name(pctx)
        thumb = _thumb(pctx)
        templ = _get_template_via_prop21(pctx)
        upn   = _upn(pctx) or ""

        if exclude_additional and templ and "Additional Identity" in templ:
            continue

        # Duplicera in i Memory-store och använd KOPIANS pekare
        pcopy = PCERT_CONTEXT()
        ok = crypt32.CertAddCertificateContextToStore(mem, pctx, CERT_STORE_ADD_ALWAYS, ctypes.byref(pcopy))
        if ok and pcopy:
            items.append((pcopy, name, thumb, templ, upn))
        else:
            # sista utväg – använd original (men vi håller 'coll' öppet tills vi är klara)
            items.append((pctx, name, thumb, templ, upn))

    # Prioritering: template-match -> UPN-domän -> 6-teckens subject -> övriga
    def keyfn(t):
        _p, name, _thumb, templ, upn = t
        pref_hit    = 0 if (prefer_template_contains and (prefer_template_contains.lower() in (templ or "").lower())) else 1
        dom_penalty = 0 if upn.lower().endswith("@handelsbanken.se") else 1
        subj_penalty= 0 if len((name or "").strip()) == 6 else 1
        add_penalty = 1 if (templ and "Additional Identity" in templ) else 0
        return (pref_hit, dom_penalty, subj_penalty, add_penalty, name or "")

    items.sort(key=keyfn)
    return mem, items

# ---- Nyckelaccess + signering ----
def _acquire_key(pctx: PCERT_CONTEXT):
    h = HANDLE(); ks = DWORD(0); must_free = BOOL(False)
    base = (CRYPT_ACQUIRE_USE_PROV_INFO_FLAG |
            CRYPT_ACQUIRE_CACHE_FLAG |
            CRYPT_ACQUIRE_PREFER_NCRYPT_KEY_FLAG |
            CRYPT_ACQUIRE_ALLOW_NCRYPT_KEY_FLAG)
    if crypt32.CryptAcquireCertificatePrivateKey(pctx, base, None,
                                                ctypes.byref(h), ctypes.byref(ks), ctypes.byref(must_free)):
        return h, ks.value, (ks.value == CERT_NCRYPT_KEY_SPEC), bool(must_free.value)
    base2 = (CRYPT_ACQUIRE_USE_PROV_INFO_FLAG | CRYPT_ACQUIRE_CACHE_FLAG)
    if crypt32.CryptAcquireCertificatePrivateKey(pctx, base2, None,
                                                ctypes.byref(h), ctypes.byref(ks), ctypes.byref(must_free)):
        return h, ks.value, (ks.value == CERT_NCRYPT_KEY_SPEC), bool(must_free.value)
    raise OSError("CryptAcquireCertificatePrivateKey misslyckades.")

def _get_cng_alg_group(hkey: HANDLE) -> str:
    size = DWORD(0)
    st = ncrypt.NCryptGetProperty(hkey, "Algorithm Group", None, 0, ctypes.byref(size), 0)
    if st != 0 or size.value == 0: return ""
    buf = (ctypes.c_wchar * (size.value // ctypes.sizeof(ctypes.c_wchar)))()
    st = ncrypt.NCryptGetProperty(hkey, "Algorithm Group", ctypes.byref(buf), size, ctypes.byref(size), 0)
    if st != 0: return ""
    return ctypes.wstring_at(ctypes.byref(buf))

def _sign_cng(hkey: HANDLE, data: bytes, alg_group: str) -> bytes:
    digest = hashlib.sha256(data).digest()
    inbuf  = (ctypes.c_ubyte * len(digest)).from_buffer_copy(digest)
    pcb    = DWORD(0)
    if (alg_group or "").upper().startswith("RSA"):
        pad = BCRYPT_PKCS1_PADDING_INFO("SHA256")
        st = ncrypt.NCryptSignHash(hkey, ctypes.byref(pad), inbuf, len(digest), None, 0, ctypes.byref(pcb), BCRYPT_PAD_PKCS1)
        if st != 0: raise OSError(f"NCryptSignHash (size,RSA) status=0x{st:08X}")
        out = (ctypes.c_ubyte * pcb.value)()
        st = ncrypt.NCryptSignHash(hkey, ctypes.byref(pad), inbuf, len(digest), out, pcb.value, ctypes.byref(pcb), BCRYPT_PAD_PKCS1)
        if st != 0: raise OSError(f"NCryptSignHash (RSA) status=0x{st:08X}")
        return bytes(out[:pcb.value])
    else:
        st = ncrypt.NCryptSignHash(hkey, None, inbuf, len(digest), None, 0, ctypes.byref(pcb), 0)
        if st != 0: raise OSError(f"NCryptSignHash (size) status=0x{st:08X}")
        out = (ctypes.c_ubyte * pcb.value)()
        st = ncrypt.NCryptSignHash(hkey, None, inbuf, len(digest), out, pcb.value, ctypes.byref(pcb), 0)
        if st != 0: raise OSError(f"NCryptSignHash status=0x{st:08X}")
        return bytes(out[:pcb.value])

def _sign_capi(hprov: HANDLE, key_spec: int, data: bytes) -> bytes:
    hhash = HANDLE()
    if not advapi32.CryptCreateHash(hprov, CALG_SHA256, None, 0, ctypes.byref(hhash)):
        raise OSError("CryptCreateHash misslyckades.")
    try:
        inbuf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        if not advapi32.CryptHashData(hhash, inbuf, len(data), 0):
            raise OSError("CryptHashData misslyckades.")
        sl = DWORD(0)
        if not advapi32.CryptSignHashW(hhash, key_spec, None, 0, None, ctypes.byref(sl)):
            raise OSError("CryptSignHash (size) misslyckades.")
        out = (ctypes.c_ubyte * sl.value)()
        if not advapi32.CryptSignHashW(hhash, key_spec, None, 0, out, ctypes.byref(sl)):
            raise OSError("CryptSignHash misslyckades.")
        return bytes(out[:sl.value])
    finally:
        advapi32.CryptDestroyHash(hhash)

# ---- Autentisering ----
def authenticate(require_scl_eku: bool = True,
                 prefer_template: Optional[str] = "User SmartCard Logon 5",
                 exclude_additional: bool = True,
                 title: str = "Smart Card Logon",
                 force_ui: bool = False) -> dict:
    """
    Auto-pick av cert, direkt PIN via signering (ingen cert-dialog i normalläget).
    Returnerar {'subject','thumbprint','template','upn'} och uppdaterar _LOGIN_INFO.
    """
    if sys.platform != "win32":
        raise RuntimeError("Smartcard-auth kräver Windows.")

    # Viktigt: 'global' först i funktionen
    global _LOGIN_INFO

    # Öppna stores
    coll = my = smart = mem = None
    coll, my, smart = _open_collection()

    # === Vi stänger stores FÖRST när vi är helt klara (längre ned) ===
    mem, entries = _filtered_memory_store(
        coll,
        require_scl=require_scl_eku,
        prefer_template_contains=prefer_template,
        exclude_additional=exclude_additional
    )
    if not entries:
        # städa innan vi kastar
        if mem:   crypt32.CertCloseStore(mem,   0)
        if smart: crypt32.CertCloseStore(smart, 0)
        if my:    crypt32.CertCloseStore(my,    0)
        if coll:  crypt32.CertCloseStore(coll,  0)
        raise RuntimeError("Hittade inga lämpliga smartcard-certifikat (privat nyckel + EKU-filter).")

    # Auto-pick: första (bäst matchade) – PEKARE ÄR KOPIAN I 'mem'
    pick_ctx = entries[0][0]

    # Läs info (kräver att ctx fortfarande är giltig -> därför stänger vi inte än)
    info = {
        "subject":    _name(pick_ctx),
        "thumbprint": _thumb(pick_ctx),
        "template":   _get_template_via_prop21(pick_ctx),
        "upn":        _upn(pick_ctx),
    }

    # PIN via signering (triggar KSP/CSP PIN UI)
    hkey, ks, is_cng, caller_free = _acquire_key(pick_ctx)
    challenge = b"TradeGUI-login: challenge\x00"
    if is_cng:
        alg = _get_cng_alg_group(hkey) or ""
        _ = _sign_cng(hkey, challenge, alg)
        if caller_free:
            ncrypt.NCryptFreeObject(hkey)
    else:
        use_spec = AT_SIGNATURE if ks in (AT_SIGNATURE, AT_KEYEXCHANGE) else ks
        _ = _sign_capi(hkey, use_spec, challenge)

    # Cache + env
    _LOGIN_INFO = info
    os.environ["TRADER_NAME"] = (info.get("subject") or "").strip()
    os.environ["TRADER_UPN"]  = (info.get("upn") or "").strip()

    # --- Nu kan vi stänga stores tryggt ---
    if mem:   crypt32.CertCloseStore(mem,   0)
    if smart: crypt32.CertCloseStore(smart, 0)
    if my:    crypt32.CertCloseStore(my,    0)
    if coll:  crypt32.CertCloseStore(coll,  0)

    return info

def authenticate_once(require_scl_eku: bool = True,
                      prefer_template: Optional[str] = "User SmartCard Logon 5",
                      exclude_additional: bool = True,
                      title: str = "Smart Card Logon",
                      force_ui: bool = False) -> dict:
    """PIN vid uppstart; återanvänd _LOGIN_INFO därefter under samma process."""
    global _LOGIN_INFO
    if _LOGIN_INFO:
        return _LOGIN_INFO
    info = authenticate(require_scl_eku=require_scl_eku,
                        prefer_template=prefer_template,
                        exclude_additional=exclude_additional,
                        title=title,
                        force_ui=force_ui)
    _LOGIN_INFO = info
    return info

def get_logged_in_trader() -> str:
    return (( _LOGIN_INFO or {} ).get("subject") or "").strip()

def get_logged_in_upn() -> str:
    return (( _LOGIN_INFO or {} ).get("upn") or "").strip()

def ensure_smartcard_login_or_exit():
    """Gör en (1) inloggning och avslutar på fel/avbrott. Cachas för processen."""
    global _LOGIN_INFO
    try:
        info = authenticate_once()
        _LOGIN_INFO = info
        os.environ["TRADER_NAME"] = (info.get("subject") or "").strip()
        os.environ["TRADER_UPN"]  = (info.get("upn") or "").strip()
        print(f"[Smartcard] OK: {info['subject']} tp={info['thumbprint'][:12]}…")
    except Exception as e:
        try:
            ctypes.windll.user32.MessageBoxW(0, f"Smartcard-inloggning misslyckades:\n{e}", "Login", 0x10)
        except Exception:
            pass
        sys.exit(1)

if __name__ == "__main__":
    try:
        res = authenticate_once()
        print("✔ Login OK")
        print(" Subject :", res.get("subject"))
        print(" Thumb   :", res.get("thumbprint"))
        print(" Template:", res.get("template"))
        sys.exit(0)
    except Exception as ex:
        print("✖ Login misslyckades:", ex)
        sys.exit(1)
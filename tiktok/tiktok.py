"""TikTok (bac à sable) : autorisation (échange du code) et envoi d'une vidéo en BROUILLON dans la boîte du compte autorisé.
Secrets attendus (variables d'environnement) : TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, REGIE_EXEC_KEY. Aucun jeton n'est affiché."""
import json, os, sys, urllib.parse, urllib.request

API = "https://open.tiktokapis.com"
REGIE = "https://regie-bastaps.pages.dev/api/exec/tiktok"
REDIRECT = "https://regie-bastaps.pages.dev/tiktok-verif/callback.html"
UA = "Mozilla/5.0 (algerian-mosaic-publisher)"


def req(url, data=None, headers=None, method=None):
    h = {"User-Agent": UA, **(headers or {})}
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=120) as f:
            return f.status, f.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def jeton_token(params):
    corps = urllib.parse.urlencode({"client_key": os.environ["TIKTOK_CLIENT_KEY"], "client_secret": os.environ["TIKTOK_CLIENT_SECRET"], **params}).encode()
    s, b = req(API + "/v2/oauth/token/", corps, {"Content-Type": "application/x-www-form-urlencoded"})
    d = json.loads(b or b"{}")
    if s != 200 or "access_token" not in d:
        sys.exit(f"Échec TikTok ({s}) : {d.get('error', '')} {d.get('error_description', '')}")
    return d


def regie_ecrire(d):
    corps = json.dumps({"refresh_token": d["refresh_token"], "open_id": d.get("open_id", "")}).encode()
    s, _ = req(REGIE, corps, {"Content-Type": "application/json", "X-Exec-Key": os.environ["REGIE_EXEC_KEY"]})
    if s != 200:
        sys.exit(f"Impossible de ranger le jeton dans la Régie ({s}).")


def regie_lire():
    s, b = req(REGIE, headers={"X-Exec-Key": os.environ["REGIE_EXEC_KEY"]})
    j = (json.loads(b or b"{}") or {}).get("jeton")
    if s != 200 or not j:
        sys.exit("Aucun jeton TikTok : relancer l'autorisation.")
    return j["refresh_token"]


def autoriser(code):
    d = jeton_token({"code": urllib.parse.unquote(code), "grant_type": "authorization_code", "redirect_uri": REDIRECT})
    regie_ecrire(d)
    print("Autorisation TikTok enregistrée. Portées :", d.get("scope"), "| valable (jours) :", int(d.get("refresh_expires_in", 0)) // 86400)


def brouillon(url_video):
    d = jeton_token({"grant_type": "refresh_token", "refresh_token": regie_lire()})
    if d.get("refresh_token"):
        regie_ecrire(d)
    acces = d["access_token"]
    s, vid = req(url_video)
    if s != 200:
        sys.exit(f"Vidéo introuvable ({s}) : {url_video}")
    n = len(vid)
    corps = json.dumps({"source_info": {"source": "FILE_UPLOAD", "video_size": n, "chunk_size": n, "total_chunk_count": 1}}).encode()
    s, b = req(API + "/v2/post/publish/inbox/video/init/", corps, {"Authorization": "Bearer " + acces, "Content-Type": "application/json; charset=UTF-8"})
    r = json.loads(b or b"{}")
    if s != 200 or r.get("error", {}).get("code") not in ("ok", None) or "data" not in r:
        sys.exit(f"Échec de l'initialisation ({s}) : {json.dumps(r.get('error', r))[:300]}")
    pid, up = r["data"]["publish_id"], r["data"]["upload_url"]
    s, b = req(up, vid, {"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{n - 1}/{n}", "Content-Length": str(n)}, "PUT")
    if s not in (200, 201, 206):
        sys.exit(f"Échec de l'envoi ({s}) : {b[:200]!r}")
    s, b = req(API + "/v2/post/publish/status/fetch/", json.dumps({"publish_id": pid}).encode(), {"Authorization": "Bearer " + acces, "Content-Type": "application/json; charset=UTF-8"})
    print("Brouillon envoyé. Octets :", n, "| publish_id :", pid, "| état :", json.loads(b or b"{}").get("data", {}).get("status"))


def jour():
    """Envoie en brouillon les vidéos approuvées d'aujourd'hui (liste fournie par la Régie), puis les marque comme envoyées."""
    cle = {"X-Exec-Key": os.environ["REGIE_EXEC_KEY"]}
    s, b = req("https://regie-bastaps.pages.dev/api/exec/tiktok-jour", headers=cle)
    if s != 200:
        sys.exit(f"Liste du jour indisponible ({s}).")
    items = json.loads(b).get("items", [])
    print(len(items), "vidéo(s) à envoyer en brouillon.")
    for it in items:
        print("→", it["titre"][:60])
        try:
            brouillon(it["media"])
        except SystemExit as e:
            print("Échec :", e)
            continue
        req("https://regie-bastaps.pages.dev/api/exec/tiktok-jour", json.dumps({"id": it["id"], "msg": "Brouillon envoyé dans TikTok : à publier par vous."}).encode(), {**cle, "Content-Type": "application/json"})


if __name__ == "__main__":
    if sys.argv[1] == "autoriser":
        autoriser(sys.argv[2])
    elif sys.argv[1] == "jour":
        jour()
    else:
        brouillon(sys.argv[2])

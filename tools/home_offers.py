#!/usr/bin/env python3
"""Offerte della home (v6, 29/12/2026: solo offerte ancora valide; markup della home "catalogo" del 14/12): gira su CT102 e legge posts_history.json.
Stampa due blocchi separati da <!--SPLIT-->: le 3 "offerte bomba" in alto e la griglia filtrabile della sezione offerte.

Valide (v6): lo decide offerta_viva.py, la stessa regola del canale; prezzo, sconto e nome vengono da vetrina.py, come nel video.
Ogni scheda porta data-fine (secondi): a quell'ora il browser la toglie da solo, anche se la pagina non viene piu' aggiornata.
E' la scadenza data da Amazon oppure, per tutte, la fine del periodo in cui un post puo' stare in home (VITA_ORE).
Filtri (invariati dal 26/10): blocklist titoli/brand, titoli rotti, entrambi i prezzi e sconto >= 12%,
niente largo consumo/beauty sotto 5 € con sconto < 55%, immagine https, un solo record per ASIN, una sola scheda per brand.
In alto: le 3 migliori per punteggio (>= 105) dei post degli ultimi 3 giorni; se non bastano, le migliori fra le altre (v6).
Griglia (v4): fino a 24 offerte dei post delle ultime 48 ore (72 se nelle 48 ore ce ne sono meno di 12), scelte con
punteggio + freschezza e un tetto morbido per categoria (la tecnologia vince sempre sul punteggio e riempirebbe tutto),
poi mostrate dalla piu' recente. Ogni scheda porta data-cat/off/price/ts/q per i filtri lato browser.
Le parti che cambiano solo con l'orologio stanno dentro <time>...</time>: update_site.sh v4 le toglie prima di
decidere se le offerte sono cambiate.
Esce con errore se le regole del canale non si importano o se lo storico e' illeggibile o vuoto: il sito resta com'era.
Se invece nessuna offerta e' piu' valida stampa blocchi vuoti (v6): la pagina rimanda al canale invece di mostrare offerte finite.
Gira da stdin (python3 - <history>): non puo' importare file accanto a se'."""
import datetime, html, json, math, re, sys
sys.path.insert(0, "/opt/paapi")
from pipeline import _brand_adj, BLOCKLIST_PENALTY, score_product, macro_category, product_headline, _macro_v2
from vetrina import da_mostrare, nome

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Rome")
except Exception:  # pragma: no cover - CT102 ha Python 3.11
    TZ = None

HIST = sys.argv[1] if len(sys.argv) > 1 else "/opt/paapi/data/posts_history.json"
# 26/10 (audit): stessa lista di build_props.py (video) + "scarpe" (solo sito, scelta del 17/10).
BLOCK = ["smartwatch", "orologio smart", "power bank", "magnetic", "robot aspirapolvere", "aspirapolvere senza", "scarpe"]
BROKEN_RE = re.compile(r"AmazonIt|[A-Za-z]/[A-Z0-9]{3,}")
E = html.escape

HERO_DAYS = 3          # come prima: post degli ultimi 3 giorni di calendario
VITA_ORE = 24 * (HERO_DAYS + 1)   # oltre, la scheda sparisce dalla pagina da sola anche se il sito non si aggiorna
GRID_MAX = 24
GRID_MIN = 12          # sotto questa soglia la finestra passa da 48 a 72 ore
WINDOWS_H = (48, 72)
FRESH_BONUS = 40       # punti in piu' per un post appena uscito, scendono a 0 alla fine della finestra
CAT_SHARE = 0.30       # tetto morbido: al primo giro max 30% della griglia per categoria (24 -> 8)
CAT_FLOOR = 2          # prima di tutto le 2 migliori di ogni categoria presente nella finestra

CAT_LABEL = {"tech": "Tech", "casa": "Casa & Cucina", "gaming": "Gaming", "moda": "Moda", "beauty": "Beauty", "altro": "Altro"}
SUBTAG_CAT = {"tech": "tech", "cucina_casa": "casa", "casa": "casa", "moda": "moda", "bellezza_salute": "beauty",
              "food": "altro", "sport": "altro", "giochi": "altro"}
MACRO_CAT = {"tech": "tech", "casa": "casa", "moda": "moda", "beauty": "beauty"}
SUBTAG_RE = re.compile(r"ascsubtag=hook_[A-Z]_\d{8}_([a-z_]+?)_(?:nd|fam|ninja)\b")
# 29/12/2026: di che categoria e' un prodotto lo dice prima di tutto il nome della categoria Amazon ("Giacche da uomo"), poi il titolo;
# il token dell'ascsubtag resta l'ultima parola, perche' metteva la giacca in Casa e la macchina del caffe' in Altro.
# Le righe si provano in ordine; nel titolo vince la parola che viene prima.
CATEGORIE = [(k, re.compile(v)) for k, v in (
    ("tech", r"per cellulari|giradischi|trova oggetti|^memorie\b|componenti esterni"),
    ("casa", r"macchin\w* per la pasta|orolog\w* da (?:parete|muro|tavolo)|sveglie|purificator|umidificator|mood lights"),
    ("altro", r"\bbambol|giocattol|costruzion|\blego\b|personagg|funko|puzzle|\bpiste\b|prima infanzia|seggiolin|passeggin|pannolin|biberon|tiralatte"
              r"|\bcan[ei]\b|\bgatt[io]\b|crocchett|\blatte\b|bevand[ae]|barrett|biscott|cioccolat|\bchips\b|\bpasta\b|cyclette|campeggio|bicicletta"
              r"|monopattin|aerosol|inalator|\blibri\b|chitarr|pianofort|strumenti musicali|proteic|integrator|cracker|grissin|compressor|gonfiator"),
    ("gaming", r"\bgaming\b|videogioc|da gioco\b|di gioco per pc|giochi per (?:playstation|xbox|nintendo|pc)|xbox|playstation|\bps[45]\b|nintendo"
               r"|\bgamepads?\b|fight stick"),
    ("moda", r"sneaker|scarp[ea]|\bshoes\b|\bboots\b|stival|ciabatt|pantofol|infradito|sandal|jeans|giacc|\bjacket|giubb|piumin[oi]\b(?! da spolvero)|cappott"
             r"|felp|hoodie|maglion|magli[ae]|maglietta|t-shirt|\bpolo\b|camici|pantalon|calzoncin|boxer|\btrunks\b|\bslip\b|mutand|reggisen|intimo|\bcalz[ei]"
             r"|vestit|abbigliam|orolog[io]+ (?:da polso|analogic|da uomo|da donna)|occhiali|orecchin|collan|braccial|\banell[io]\b|pendente|gioiell"
             r"|\bzain|valig|bagagli|trolley|\bbors[aeo]|portafogl|\bcintur|cinghi[ae]\b|tracoll|cappell|berrett|\bmoda\b"),
    ("beauty", r"capell|rasoi|barba|epilat|depila|spazzolin|dentifric|\bdenti\b|deodorant|styling|shampoo|bagnoschium|profum(?!ator|azion)|eau de|trucch|trucco"
               r"|\bviso\b|\bcorpo\b|\bunghie\b|crem[ae] |lamett|\bpelle\b|grooming|nivea|\bghd\b"),
    ("casa", r"cucina|\bcasa\b|caff[eè]|espresso|friggitr|microonde|\bforn[oi]\b|frullat|impastatric|sbattitor|tritatutto|centrifug|estrattor|gelat[oi]|gelatier"
             r"|granite|montalatte|bollitor|padell|pentol|coltell|bistecch|gasator|cuociriso|multi-?cooker|macchine del pane|piani cottura|piano cottura|fornell"
             r"|aspirapolver|aspirabriciol|scope? elettric|scopa|lavapaviment|lavatappet|aspirator[ie] per finestre|lavavetri|lavatric|asciugatric|lavastovigl"
             r"|frigo|congelat|\bferr[oi] (?:a |da )|stiratric|stiratura|assi da stiro|stuf[ae]|radiator|riscaldament|ventilator|condizionat|coperte|termocopert|cuscin|coprimaterass"
             r"|materass|candel|detersiv|detergent|ammorbident|bucato|carta igienica|carta assorbente|panni per|smacchiator|disinfettant|pulizia|spolvero"
             r"|plafonier|farett[oi]|lampadin|illuminazione|trapan|avvitator|giardin|tagliaerba|idropulitric|lampad|servizi di piatti|servizio piatti|tovagli|bicchier|\btazz[ae]\b|\bposate\b|mop\b|piscin|appliances|laundry"),
    ("tech", r"smartphone|cellular|televisor|\btv\b|tablet|notebook|portatil|monitor|cuffi[ae]|auricolar|altoparlant|\bcasse\b|soundbar|subwoofer|smartwatch"
             r"|fotocamer|videocamer|telecamer|camera\b|webcam|citofon|campanell|router|\brete\b|\bhub\b|docking|caricabatter|power bank|alimentator|stato solido"
             r"|\bssd\b|hard disk|micro sd|storage|schede madri|^case$|per case$|raffreddamento|tastier|mouse|stampant|streaming|multimedial|hi-fi|elettronic"
             r"|\btech\b|computing|speakers|microfon|\bebook\b|kindle|allarme"),
)]
# "Televisori" con "gaming" nel titolo resta un televisore; un mouse o un monitor "gaming" va in Gaming
GAMING_RE = re.compile(r"\bgaming\b|videogioc|xbox|playstation|\bps[45]\b|nintendo|\bgamepad\b|fight stick|da gioco\b")
MAI_GAMING_RE = re.compile(r"televisor|\btv\b|display (?:oled|led|qled)|tablet|cellular|smartphone|\brouter\b|\brete\b|stato solido|hard disk|micro sd")


def euro(n):
    """1199.0 -> '1.199,00 €' (punto per le migliaia, come su Amazon.it)."""
    return f"{n:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".") + " €"


def local(dt):
    return dt.astimezone(TZ) if TZ else dt.astimezone()


def parse_ts(e):
    try:
        ts = datetime.datetime.fromisoformat(str(e.get("ts") or e.get("posted_at_utc") or "").replace("Z", "+00:00"))   # i post di gruppo hanno solo posted_at_utc
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=datetime.timezone.utc)


def cat_key(e):
    """tech | casa | gaming | moda | beauty | altro: categoria Amazon, poi titolo, poi token del post, poi regole del canale."""
    title, fine = (e.get("title") or "").lower(), (e.get("category") or "").lower()
    if fine.strip() == "prima infanzia":      # Amazon ci mette di tutto (arricciacapelli, additivo per lavastoviglie): decide il titolo
        fine = ""
    if "videogioc" in fine and re.search(r"\bocchiali\b", title):
        return "moda"                          # gli occhiali Ray-Ban Meta: Amazon li mette nei videogiochi
    if "smartwatch" in fine and re.search(r"quarzo|analogic|cronograf|automatico", title) and "smart" not in title:
        return "moda"                          # gli orologi normali di Fossil stanno in "Smartwatch"
    if GAMING_RE.search(fine + " " + title) and not MAI_GAMING_RE.search(fine):
        return "gaming"
    for k, regola in CATEGORIE:
        if regola.search(fine):
            return k
    trovate = [(m.start(), n, k) for n, (k, regola) in enumerate(CATEGORIE) for m in [regola.search(title)] if m]
    if trovate:
        return min(trovate)[2]
    m = SUBTAG_RE.search(e.get("url") or "")
    if m and m.group(1) in SUBTAG_CAT:
        return SUBTAG_CAT[m.group(1)]
    macro = macro_category(fine)
    if macro == "altro":
        macro = _macro_v2(fine)
    return MACRO_CAT.get(macro, "altro")


def select(hist, now):
    """Le offerte ancora valide che passano i filtri del sito, dalla piu' recente; di un prodotto conta solo l'ultimo post."""
    today = now.date()
    dated = [(parse_ts(e), e) for e in hist if isinstance(e, dict)]
    recenti = [e for ts, e in dated if ts and ts <= now and (today - ts.date()).days <= HERO_DAYS]
    rows = []
    for o in da_mostrare(recenti, now):
        e, ts, s, nn, on = o["post"], parse_ts(o["post"]), o["sconto"], o["prezzo"], o["barrato"]
        title = e.get("title") or ""
        if any(b in title.lower() for b in BLOCK) or _brand_adj(title) == -BLOCKLIST_PENALTY or BROKEN_RE.search(title):
            continue
        if s < 12:
            continue
        if macro_category(e.get("category") or "") in ("largo_consumo", "beauty") and 0 < nn < 5 and s < 55:
            continue
        img = e.get("image_url") or e.get("image") or ""
        if not img.startswith("https://"):
            continue
        scade = int(o["scade"].timestamp()) if o["scade"] else 0
        fine_vita = int(ts.timestamp()) + VITA_ORE * 3600
        rows.append({"e": e, "s": s, "nn": nn, "on": on, "img": img, "ts": ts, "head": product_headline(e), "short": nome(e, 56),
                     "url": e.get("url") or "https://t.me/NomadCrazyDeals", "cat": cat_key(e), "visto": o["visto"],
                     "score": score_product(dict(e, price_now=euro(nn), saving_percent=s)),
                     "age_h": max(0.0, (now - ts).total_seconds() / 3600), "timed": scade, "fine": min(scade or fine_vita, fine_vita)})
    # se bastano a riempire la home, solo quelle col prezzo visto nelle ultime 24 ore; senno' tutte, e la nota in fondo dice la data vera
    fresche = [r for r in rows if now - r["visto"] <= datetime.timedelta(hours=24)]
    in_pagina = {root_of(r) for r in fresche if r["age_h"] <= WINDOWS_H[-1]}      # una sola scheda per marca, e i post troppo vecchi non entrano
    return fresche if len(in_pagina) >= GRID_MIN + 3 else rows


def brand_root(title):
    """Prima parola del titolo (come dedup_brand in build_props.py): 'LG OLED...' e 'LG QNED...' -> 'lg'."""
    words = re.sub(r"\s+", " ", title or "").strip().split()
    return words[0].lower().strip(",.") if words else ""


def root_of(r):
    return brand_root(r["head"] or r["e"].get("title") or "")


def dedup_brand(rows, taken=()):
    """26/10 (audit): una sola scheda per brand in home, resta la migliore per punteggio (prima erano uscite 2 TV LG insieme).
    v4: vale su tutta la home, quindi i brand gia' in alto non si ripetono nella griglia."""
    seen_b, out = set(taken), []
    for r in sorted(rows, key=lambda r: -r["score"]):
        root = root_of(r)
        if root in seen_b:
            continue
        seen_b.add(root)
        out.append(r)
    return out


def pick_hero(rows):
    """In alto: le 3 migliori con punteggio >= 105 (regola della home dal 15/06), una per brand.
    v6: se sono meno di 3 si completa con le migliori sotto soglia. Prima, senza nessuna sopra i 105 punti, la home restava quella vecchia
    con dentro le offerte finite; con una o due restava un vuoto giallo."""
    return dedup_brand(rows)[:3]


def pick_grid(rows, hero):
    """Griglia: post delle ultime 48 ore (72 se sono meno di 12), esclusi quelli in alto e i loro brand.
    Ordine di scelta = punteggio + bonus freschezza; giro 0: le CAT_FLOOR migliori di ogni categoria; giro 1: max
    CAT_SHARE della griglia per categoria; giro 2: i posti vuoti si riempiono con quello che resta. Mostrate dalla piu' recente."""
    hero_ids = {id(r) for r in hero}
    taken = {root_of(r) for r in hero}
    pool, window = [], WINDOWS_H[0]
    for window in WINDOWS_H:
        pool = dedup_brand([r for r in rows if id(r) not in hero_ids and r["age_h"] <= window], taken)
        if len(pool) >= GRID_MIN:
            break
    for r in pool:
        r["blend"] = r["score"] + FRESH_BONUS * max(0.0, 1 - r["age_h"] / window)
    pool.sort(key=lambda r: -r["blend"])
    n = min(GRID_MAX, len(pool))
    cap = max(3, math.ceil(n * CAT_SHARE))
    chosen, count = [], {}
    for r in pool:   # giro 0: le 2 migliori di ogni categoria presente (gaming e moda sono poche: senza, sparirebbero)
        if count.get(r["cat"], 0) < CAT_FLOOR and len(chosen) < n:
            chosen.append(r)
            count[r["cat"]] = count.get(r["cat"], 0) + 1
    for r in pool:
        if r not in chosen and len(chosen) < n and count.get(r["cat"], 0) < cap:
            chosen.append(r)
            count[r["cat"]] = count.get(r["cat"], 0) + 1
    for r in pool:
        if len(chosen) >= n:
            break
        if r not in chosen:
            chosen.append(r)
    return order_recent(chosen), window


def order_recent(rows):
    """Dalla piu' recente; i post di gruppo hanno lo stesso orario: a pari orario alterno le categorie."""
    out, groups = [], {}
    for r in sorted(rows, key=lambda r: (-r["ts"].timestamp(), -r["score"])):
        groups.setdefault(r["ts"], []).append(r)
    for ts in sorted(groups, reverse=True):
        g, last = groups[ts], None
        while g:
            i = next((k for k, r in enumerate(g) if r["cat"] != last), 0)
            r = g.pop(i)
            out.append(r)
            last = r["cat"]
    return out


def quando_it(dt, now):
    """<time>oggi alle 14:32</time> / ieri alle 18:05 / il 7/11 alle 9:10, ora di Roma. Il browser lo ricalcola quando si apre la pagina."""
    t, giorni = local(dt), (local(now).date() - local(dt).date()).days
    testo = ("oggi" if giorni == 0 else "ieri" if giorni == 1 else f"il {t.day}/{t.month}") + f" alle {t:%H:%M}"
    return f'<time datetime="{t.isoformat(timespec="minutes")}" data-ts="{int(dt.timestamp())}" data-fmt="upd">{testo}</time>'


def flags(r):
    """12/12: resta solo l'etichetta 'A tempo' (scadenza data da Amazon). Il bollino 'Bomba' sulle offerte dal 40% in su
    ripeteva la percentuale gia' scritta accanto: per quelle c'e' il filtro 'Sconto dal 40%' (data-off)."""
    return '<b class="tm">A tempo</b>' if r["timed"] else ""   # alla scadenza il browser toglie tutta la scheda (data-fine)


def hero_card(r, cls):
    """Riquadro dell'apertura (home "catalogo", 14/12/2026). La classe p-card resta: update_site.sh la cerca
    per capire che il generatore ha prodotto qualcosa."""
    return (f'<a class="p-card t up {cls}" data-fine="{r["fine"]}" href="{E(r["url"])}" target="_blank" rel="sponsored nofollow noopener">\n'
            f'  <span class="t-pic"><img src="{E(r["img"])}" alt="" width="500" height="500"><b class="off">−{r["s"]}%</b>{flags(r)}</span>\n'
            f'  <span class="t-name">{E(r["short"])}</span>\n'
            f'  <span class="t-price"><strong>{euro(r["nn"])}</strong> <s>{euro(r["on"])}</s></span>\n'
            f'</a>')


# chi cerca "telefono" vuole anche uno "smartphone": le altre parole per la stessa cosa si aggiungono al testo in cui si cerca
SINONIMI = [(re.compile(rf"\b(?:{g.replace(' ', '|')})\b"), g.replace("|", " ")) for g in (
    "scarpe scarpa sneaker sneakers", "telefono telefonino cellulare cellulari smartphone", "cuffie auricolari", "tv televisore televisori televisione",
    "pc computer notebook laptop chromebook", "friggitrice airfryer", "phon asciugacapelli", "giacca giacche giubbotto giubbino piumino", "zaino zaini zainetto")]


def search_text(r):
    e = r["e"]
    parts = [r["head"], e.get("title") or "", e.get("brand") or "", e.get("category") or "", CAT_LABEL[r["cat"]]]
    words, out = re.sub(r"\s+", " ", " ".join(parts).lower()).split(" "), []
    for w in words:   # parole uniche, per non gonfiare la pagina
        if w and w not in out:
            out.append(w)
    testo = " ".join(out)
    return " ".join(out + [w for regola, altre in SINONIMI if regola.search(testo) for w in altre.split() if w not in out])


def deal(r, i, alto=False):
    """Riquadro della griglia; c0..c3 e' la tinta a rotazione. alto=True: copia nascosta di un'offerta dell'apertura, che si vede solo
    quando qualcuno cerca o filtra (prima "iphone" non trovava l'iPhone in prima fila). data-p = punteggio: se una delle tre in alto
    scade, il browser ci mette la migliore della griglia."""
    ts = int(r["ts"].timestamp())
    return (f'<li class="it c{i % 4}" data-r {"data-alto hidden " if alto else ""}data-fine="{r["fine"]}" data-p="{r["score"]:.0f}" data-cat="{r["cat"]}" data-off="{r["s"]}" data-price="{r["nn"]:.2f}" data-ts="{ts}" data-q="{E(search_text(r))}">\n'
            f'<a href="{E(r["url"])}" target="_blank" rel="sponsored nofollow noopener">\n'
            f'  <span class="it-pic"><img src="{E(r["img"])}" alt="" width="500" height="500" loading="lazy" decoding="async"><b class="off">−{r["s"]}%</b>{flags(r)}</span>\n'
            f'  <span class="it-name">{E(r["short"])}</span>\n'
            f'  <span class="it-price"><strong>{euro(r["nn"])}</strong> <s>{euro(r["on"])}</s></span>\n'
            f'</a></li>')


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    hist = json.load(open(HIST, encoding="utf-8"))
    if not isinstance(hist, list) or not any(isinstance(e, dict) and parse_ts(e) for e in hist):
        raise SystemExit("storico dei post vuoto o rovinato: il sito resta com'era")
    rows = select(hist, now)
    hero = pick_hero(rows)
    grid, window = pick_grid(rows, hero)
    print("\n".join(hero_card(r, c) for r, c in zip(hero, ("h0", "h1", "h2"))))
    print("<!--SPLIT-->")
    print('<ul class="grid" id="grid">')
    print("\n".join([deal(r, i) for i, r in enumerate(grid)] + [deal(r, i, alto=True) for i, r in enumerate(hero, len(grid))]))
    print('</ul>')
    if not grid:
        print(f'<p class="empty" id="vuota">Le {"altre " if hero else ""}offerte di questi giorni sono sul canale Telegram.</p>')
    # di quando sono: il controllo meno recente fra le offerte mostrate, cosi' la frase vale per tutte
    visto = min((r["visto"] for r in hero + grid), default=None)
    print(f'<p class="note" data-window="{window}" data-fatta="{int(now.timestamp())}">' + (
          f'Offerte uscite sul canale negli ultimi giorni, prezzi controllati {quando_it(visto, now)}. ' if visto else "") +
          "I prezzi possono cambiare: vale quello che vedi su Amazon.</p>")
    sys.stderr.write(f"home_offers v6: hero={len(hero)} griglia={len(grid)} finestra={window}h categorie="
                     f"{ {k: sum(r['cat'] == k for r in grid) for k in CAT_LABEL} }\n")


if __name__ == "__main__":
    main()

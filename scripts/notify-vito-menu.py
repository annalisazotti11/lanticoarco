#!/usr/bin/env python3
"""Notify the owner about actual Vito menu edits, without an AI service."""
import argparse
import email.utils
import imaplib
import json
import os
import re
import smtplib
import ssl
import subprocess
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

PATH = "data/menu.json"
REPO = "annalisazotti11/lanticoarco"
MATCH = re.compile(r"^Menu aggiornato dal gestionale\s*\(Vito\)\s*$", re.I)
PRIVATE = re.compile(r"password|passwd|secret|token|credential|api.?key|authorization|cookie|(?:^|_)pin(?:$|_)|(?:^|_)cf(?:$|_)", re.I)
LABELS = {"name":"nome", "desc":"ingredienti/descrizione", "price":"prezzo",
          "prices":"varianti/prezzi", "available":"disponibilità", "image":"foto",
          "allergens":"allergeni", "visible":"visibilità", "featured":"in evidenza",
          "hours":"orari", "openDays":"giorni di apertura", "openFrom":"apertura",
          "openTo":"chiusura", "announcement":"avviso", "title":"titolo",
          "text":"testo", "active":"attiva", "section":"categoria",
          "group":"gruppo", "supplements":"supplementi", "note":"note",
          "frozen":"surgelato", "short":"descrizione breve"}
INFO = {"hours","openDays","openFrom","openTo","coverCharge","announcement",
        "notes","products","frozenLegend","allergenNote"}
MISSING = object()

def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()

def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k,v in value.items()
                if k not in {"id", "updatedAt", "schema"} and not PRIVATE.search(k)}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value

def entities(doc):
    out = {}
    out[("info","info")] = ("Informazioni pizzeria", clean(
        {k:v for k,v in doc.get("info", {}).items() if k in INFO}))
    for g in doc.get("groups", []):
        out[("group",g["id"])] = ("Gruppo: "+g["name"], clean(g))
    for s in doc.get("sections", []):
        out[("section",s["id"])] = ("Categoria: "+s["name"],
            clean({k:v for k,v in s.items() if k!="items"}))
        for item in s.get("items", []):
            key = ("item", item["id"])
            if key in out:
                raise ValueError("ID prodotto duplicato: confronto interrotto")
            out[key] = (s["name"]+" / "+item["name"],
                        {**clean(item),"section":s["name"]})
    for p in doc.get("promos", []):
        out[("promo",p["id"])] = ("Promozione: "+p.get("title",""),clean(p))
    out[("settings","settings")] = ("Impostazioni pubbliche",
        clean({k:v for k,v in doc.get("settings",{}).items() if k in {"totem","builder","menuUrl"}}))
    return out

def display(v):
    if v is MISSING: return "(assente)"
    if isinstance(v,bool): return "sì" if v else "no"
    if isinstance(v,str): return v or "(vuoto)"
    return json.dumps(v,ensure_ascii=False,sort_keys=True)

def changes(old,new):
    a,b = entities(old),entities(new)
    lines = []
    for key in sorted(a.keys() | b.keys()):
        if key not in a:
            name, fields = b[key]
            lines.append("+ Aggiunto: "+name+" | "+display(fields))
        elif key not in b:
            name, fields = a[key]
            lines.append("- Rimosso: "+name+" | "+display(fields))
        else:
            oldname,x = a[key]
            name,y = b[key]
            for field in sorted(x.keys() | y.keys()):
                before,after = x.get(field,MISSING),y.get(field,MISSING)
                if before != after:
                    lines.append("• "+name+" — "+LABELS.get(field,field)+": "+
                                 display(before)+" → "+display(after))
    return lines

def load(sha):
    return json.loads(git("show",sha+":"+PATH))

def report(sha):
    if not MATCH.fullmatch(git("show","-s","--format=%s",sha)):
        return None
    parents = git("show","-s","--format=%P",sha).split()
    if not parents: return None
    parent = parents[0]
    if not git("diff","--name-only",parent,sha,"--",PATH):
        return None
    lines = changes(load(parent),load(sha))
    if not lines: return None
    when = datetime.fromisoformat(git("show","-s","--format=%cI",sha))
    when = when.astimezone(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y %H:%M")
    subject = "L'Antico Arco | Modifiche di Vito [AA-VITO:"+sha+"]"
    body = "Pubblicazione di Vito: "+when+"\n\n"+"\n".join(lines)+\
           "\n\nhttps://github.com/"+REPO+"/commit/"+sha+"\n"
    return subject,body

def send(sha,subject,body):
    account = os.environ.get("VITO_MAIL_ACCOUNT","").strip()
    password = os.environ.get("VITO_MAIL_APP_PASSWORD","").replace(" ","")
    if not account or not password:
        raise RuntimeError("Configura i due segreti VITO_MAIL_ACCOUNT e VITO_MAIL_APP_PASSWORD.")
    message_id = "<aa-vito."+sha+"@lanticoarco.github-actions>"
    ctx = ssl.create_default_context()
    # Gmail records SMTP-sent messages in Sent; check the unique ID before any retry.
    with imaplib.IMAP4_SSL("imap.gmail.com",993,ssl_context=ctx) as imap:
        imap.login(account,password)
        status,boxes = imap.list()
        if status != "OK": raise RuntimeError("Impossibile leggere le cartelle Gmail.")
        sent = None
        for line in boxes:
            m = re.match(rb'^\(([^)]*)\)\s+(?:"[^"]*"|NIL)\s+(.+)$',line or b"")
            if m and b"\\Sent" in m.group(1).split():
                sent = m.group(2).decode("ascii"); break
        if not sent or imap.select(sent,readonly=True)[0]!="OK":
            raise RuntimeError("Impossibile verificare i duplicati nella posta inviata.")
        status,data = imap.search(None,"HEADER","Message-ID",'"'+message_id+'"')
        if status!="OK": raise RuntimeError("Verifica duplicati non riuscita.")
        if data and data[0].strip():
            print("Notifica già inviata:",sha); return
    msg = EmailMessage()
    msg["From"],msg["To"],msg["Subject"] = account,account,subject
    msg["Date"] = email.utils.formatdate(localtime=False)
    msg["Message-ID"] = message_id
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com",465,context=ctx,timeout=30) as smtp:
        smtp.login(account,password)
        smtp.send_message(msg)
    print("Notifica inviata:",sha)

def self_test():
    a={"sections":[{"id":"s","name":"Pizze","items":[{"id":"i","name":"Margherita","price":5}]}],
       "info":{"wifi":{"password":"old"}},"updatedAt":"old"}
    b=json.loads(json.dumps(a))
    b["updatedAt"]="new"; b["info"]["wifi"]["password"]="new"
    assert changes(a,b)==[]
    b["sections"][0]["items"][0]["price"]=6
    assert changes(a,b)==["• Pizze / Margherita — prezzo: 5 → 6"]
    b["sections"][0]["items"].append({"id":"j","name":"Diavola","price":7})
    assert any("Aggiunto" in line and "Diavola" in line for line in changes(a,b))
    assert MATCH.fullmatch("Menu aggiornato dal gestionale (Vito)")
    assert not MATCH.fullmatch("Aggiorna traduzioni incrementali del menu")
    assert clean({"password":"x","nested":{"apiKey":"x","price":4}})=={"nested":{"price":4}}
    print("Test di confronto superati.")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--before")
    parser.add_argument("--after")
    parser.add_argument("--test-commit")
    args=parser.parse_args()
    self_test()
    if args.test_commit:
        if not re.fullmatch(r"[0-9a-f]{40}",args.test_commit):
            raise ValueError("Indicare SHA completo.")
        subprocess.run(["git","merge-base","--is-ancestor",args.test_commit,"HEAD"],check=True)
        result=report(args.test_commit)
        print("Test senza invio: modifiche rilevate." if result else "Test senza invio: nessuna modifica rilevata.")
        return
    if not args.before and not args.after: return
    for sha in (args.before,args.after):
        if not sha or not re.fullmatch(r"[0-9a-f]{40}",sha) or sha=="0"*40:
            raise ValueError("Intervallo commit non valido.")
    for sha in git("rev-list","--reverse",args.before+".."+args.after).splitlines():
        result=report(sha)
        if result: send(sha,*result)
    print("Controllo terminato.")

if __name__=="__main__":
    main()

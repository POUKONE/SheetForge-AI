"""Optional language hints. No business threshold or computed answer lives here."""
import re


# Alternatives are only considered when the corresponding column exists.
SYNONYMS = [
    ('chiffre d affaire','chiffre affaire','ca','revenue','sales revenue'),
    ('prix unitaire','prix unite','unit price'),
    ('montant','amount'), ('quantite','qty','quantity'), ('stock','stock disponible'),
    ('ville','city'),('pays','country'),('region','zone geographique'),
    ('client','customer'),('fournisseur','supplier'),('produit','product'),
    ('statut','status','etat'),('categorie','category'),('date','jour'),
    ('consommation','consommation kwh','energie consommee','kwh'),
    ('surface','surface m2','superficie'),('cout','cout eur','cost'),
    ('departement','department'),('duree','duration'),('site','implantation'),
    ('age','age an'),('temperature','temperature c'),('service','unite de soin'),
    ('effectif','nombre employe'),('salaire','salaire mensuel'),
    ('frais scolarite','frais de scolarite'),('note cc','controle continu'),
    ('annee etude','annee'),('moyenne generale','moyenne'),
    ('budget cours','budget'),('note finale','note final')
]


def forms(key):
    result={key}
    for alternatives in SYNONYMS:
        if key in alternatives:
            result.update(alternatives)
    short=re.sub(r' (?:eur|usd|fcfa|kg|km|m2|kwh|h|heure|jour|litre|unite)$','',key)
    if short:
        result.add(short)
    return result


def variants(value):
    # Basic French inflection, without inferring synonyms of business decisions.
    result={value}
    if value.endswith('e'):
        result.add(value+'e')
    if value.endswith('ee'):
        result.add(value[:-1])
    return result

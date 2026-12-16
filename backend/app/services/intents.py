"""Reproducible, offline supervised intent model. No user data in training."""
from functools import lru_cache
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.pipeline import make_pipeline
from .dialogue import norm

EXAMPLES = {
    'count': 'combien de X|nombre de X|effectif des X|compte les X|combien y a t il de X|how many X|denombre les X|quel est le nombre de X|combien sont X|repartition des X|on a combien de X',
    'sum': 'total X|somme de X|additionne les X|montant total de X|cumul de X|X cumule|combien au total pour X|sum of X|X total|budget total X',
    'avg': 'moyenne de X|en moyenne X|X moyen|valeur moyenne de X|average X|moyenne generale des X|calcule la moyenne X|X moyenne',
    'min': 'minimum de X|plus petit X|X le moins eleve|plus faible X|X minimal|X la plus basse|min X',
    'max': 'maximum de X|plus grand X|X le plus eleve|plus fort X|X maximal|X la plus haute|max X',
    'distinct': 'combien de X differents|nombre de X distincts|X uniques|valeurs distinctes de X|combien de X uniques|nombre de valeurs uniques de X',
    'missing': 'valeurs manquantes de X|combien de X vides|X manquants|cases vides X|nombre de cellules vides pour X|donnees absentes de X',
    'rate': 'pourcentage de X|proportion de X|taux de X|quelle part des X|part de X|quel pourcentage sont X|ratio de X|en pourcentage X',
    'summary': 'resume ce fichier|de quoi parle ce classeur|que contient ce dataset|presente les donnees|fais une synthese|analyse ce fichier|vue globale|quelles sont les feuilles|liste les colonnes|explique moi ce tableau',
    'other': 'pourquoi X|quand X|quelle sera X|modifie X|supprime X|prevision X|qui est X|quelle est la cause de X|donne moi un conseil sur X|bonjour|compare X et Y'
}


def training_data():
    for label,examples in EXAMPLES.items():
        for example in examples.split('|'):
            for value in ('ventes','clients','temperatures','dossiers','commandes','produits'):
                for suffix in ('',' par region',' en ligne'):
                    yield example.replace('X',value)+suffix,label


@lru_cache(maxsize=1)
def train():
    x,y=zip(*dict(training_data()).items())
    return make_pipeline(TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True),
                         LinearSVC(C=3,random_state=0)).fit(x,y)


def intent(text):
    model=train()
    scores=model.decision_function([norm(text)])[0]
    best=scores.argsort()
    return str(model.classes_[best[-1]]) if scores[best[-1]]-scores[best[-2]]>.23 else 'other'

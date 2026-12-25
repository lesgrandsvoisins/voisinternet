"""
Compte, en LECTURE SEULE, les endroits de la base où un nom d'hôte est écrit en dur (par défaut l'ancien « new.lesgrandsvoisins.com »).

    manage.py compter_hote                                   # total par table et colonne, avec les identifiants des lignes
    manage.py compter_hote --hote transition.lesgrandsvoisins.com

N'écrit rien. L'historique (révisions, journaux) est compté à part : il n'est pas servi aux visiteurs.
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import models
from django.db.models.functions import Cast

HISTORIQUE = {"wagtailcore.revision", "wagtailcore.pagelogentry", "wagtailcore.modellogentry", "admin.logentry"}
IGNORES = {"sessions.session"}


class Command(BaseCommand):
    help = "Compte les occurrences d'un nom d'hôte dans la base (lecture seule)."

    def add_arguments(self, parser):
        parser.add_argument("--hote", default="new.lesgrandsvoisins.com")

    def handle(self, *args, hote, **options):
        servi, historique = [], []
        for modele in apps.get_models():
            meta = modele._meta
            if meta.proxy or not meta.managed or meta.label_lower in IGNORES or meta.app_label == "wagtailsearch":
                continue
            for champ in meta.local_concrete_fields:
                if not isinstance(champ, (models.CharField, models.TextField, models.JSONField)):
                    continue
                lignes = modele._base_manager.all()
                if hasattr(lignes, "rewrite"):  # modeltranslation : lire la colonne demandée, pas celle de la langue active
                    lignes = lignes.rewrite(False)
                lignes = lignes.annotate(texte_brut=Cast(champ.attname, models.TextField())).filter(texte_brut__icontains=hote)
                trouves = list(lignes.order_by("pk").values_list("pk", "texte_brut"))
                if trouves:
                    total = sum(texte.lower().count(hote.lower()) for _, texte in trouves)
                    cible = historique if meta.label_lower in HISTORIQUE else servi
                    cible.append((meta.label_lower, champ.column, total, [pk for pk, _ in trouves]))
        for titre, resultats in (("Contenu en service", servi), ("Historique (non servi)", historique)):
            self.stdout.write(f"{titre} : {sum(r[2] for r in resultats)} occurrence(s) de {hote}")
            for table, colonne, total, ids in resultats:
                suite = "…" if len(ids) > 10 else ""
                self.stdout.write(f"  {table}.{colonne} : {total} dans {len(ids)} ligne(s), id {', '.join(map(str, ids[:10]))}{suite}")
        self.stdout.write("Lecture seule : rien n'a été modifié.")

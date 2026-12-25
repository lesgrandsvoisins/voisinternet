import base64
import json
from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.base import ContentFile
from django.core.files.images import ImageFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from wagtail.models import Locale

from .models import AssociationPage, Author, BlogIndexPage, BlogPostPage, HomePage, PolePage, ProjectPage, StandardPage
from .qmd import (
    export_blogpost_qmd, export_polepage_qmd, export_projectpage_qmd, export_standardpage_qmd, import_blogpost_qmd,
    import_polepage_qmd, import_projectpage_qmd, import_standardpage_qmd,
)

# PNG 1x1 valide (Wagtail traite réellement le fichier — génère des renditions — donc un
# contenu bidon ferait échouer Image.objects.create/get_rendition dans les tests).
_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _grant_wagtail_admin_access(user):
    # /cms/… exige wagtailadmin.access_admin (require_admin_access) avant même que la vue
    # ne s'exécute — distinct du groupe « Administration » (core), vérifié en plus par
    # qmd_export_view/qmd_import_view eux-mêmes.
    user.user_permissions.add(Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin"))


class QmdRoundTripTests(TestCase):
    def setUp(self):
        self.fr = Locale.objects.get(language_code="fr")
        self.blog_index = BlogIndexPage.objects.get(locale=self.fr)
        author = Author.objects.create(name="Voisine", locale=self.fr)
        self.page = BlogPostPage(
            title="Article de test", slug="article-de-test", date=timezone.now(),
            author=author, excerpt="Un chapeau.",
            body="<p>Un <strong>paragraphe</strong> avec une <a href=\"https://example.org\">source</a>.</p>",
        )
        self.blog_index.add_child(instance=self.page)
        self.page.save_revision().publish()

    def test_export_then_import_updates_the_same_page(self):
        qmd = export_blogpost_qmd(self.page)
        self.assertIn(f"key: {self.page.translation_key}", qmd)
        self.assertIn("lang: fr", qmd)

        imported = import_blogpost_qmd(qmd)

        self.assertEqual(imported.pk, self.page.pk)
        self.assertEqual(BlogPostPage.objects.filter(translation_key=self.page.translation_key).count(), 1)
        self.assertIn("paragraphe", imported.body)
        self.assertIn('href="https://example.org"', imported.body)

    def test_import_with_unknown_key_creates_a_new_page(self):
        qmd = (
            "---\n"
            "title: Nouvel article\n"
            "lang: fr\n"
            "slug: nouvel-article\n"
            "---\n\n"
            "Un simple paragraphe.\n"
        )
        page = import_blogpost_qmd(qmd)
        self.assertIsNotNone(page.pk)
        self.assertEqual(page.slug, "nouvel-article")
        self.assertEqual(page.get_parent().specific, self.blog_index)

    def test_import_new_language_creates_a_translation_of_the_existing_key(self):
        en = Locale.objects.get_or_create(language_code="en")[0]
        BlogIndexPage.objects.filter(locale=self.fr).first().copy_for_translation(en, copy_parents=True)

        qmd = (
            "---\n"
            f"key: {self.page.translation_key}\n"
            "lang: en\n"
            "title: Test article\n"
            "slug: test-article\n"
            "---\n\n"
            "A translated paragraph.\n"
        )
        translated = import_blogpost_qmd(qmd)

        self.assertNotEqual(translated.pk, self.page.pk)
        self.assertEqual(translated.translation_key, self.page.translation_key)
        self.assertEqual(translated.locale, en)
        self.assertIn("translated paragraph", translated.body)

    def test_wagtail_image_embed_round_trips_as_a_managed_embed(self):
        from wagtail.images.models import Image

        image = Image.objects.create(title="Photo", file=ImageFile(BytesIO(_PNG_1X1), name="photo.png"))
        self.page.body = f'<embed embedtype="image" id="{image.pk}" format="fullwidth" alt="Une photo"/>'
        self.page.save_revision().publish()

        qmd = export_blogpost_qmd(self.page)
        self.assertIn(f'"wagtail-image:{image.pk}:fullwidth"', qmd)

        imported = import_blogpost_qmd(qmd)
        self.assertIn(f'<embed embedtype="image" id="{image.pk}"', imported.body)
        self.assertIn('alt="Une photo"', imported.body)
        self.assertIn('format="fullwidth"', imported.body)

    def test_document_link_round_trips_as_a_managed_link(self):
        from wagtail.documents.models import Document

        document = Document.objects.create(title="Compte-rendu", file=ContentFile(b"contenu", name="cr.pdf"))
        self.page.body = f'<p>Voir le <a linktype="document" id="{document.pk}">compte-rendu</a>.</p>'
        self.page.save_revision().publish()

        qmd = export_blogpost_qmd(self.page)
        self.assertIn(f'"wagtail-document:{document.pk}"', qmd)

        imported = import_blogpost_qmd(qmd)
        self.assertIn(f'<a linktype="document" id="{document.pk}">compte-rendu</a>', imported.body)

    def test_page_link_round_trips_as_a_managed_link(self):
        target = self.blog_index.get_parent()  # HomePage : forcément déjà là (seed)
        self.page.body = f'<p>Voir <a linktype="page" id="{target.pk}">l\'accueil</a>.</p>'
        self.page.save_revision().publish()

        qmd = export_blogpost_qmd(self.page)
        self.assertIn(f'"wagtail-page:{target.pk}"', qmd)

        imported = import_blogpost_qmd(qmd)
        self.assertIn(f'<a linktype="page" id="{target.pk}">l\'accueil</a>', imported.body)

    def test_pull_quote_span_round_trip(self):
        self.page.body = '<p>Texte avec <span class="pull">une citation en exergue</span> au milieu.</p>'
        self.page.save_revision().publish()

        qmd = export_blogpost_qmd(self.page)
        self.assertIn("[une citation en exergue]{.pull}", qmd)

        imported = import_blogpost_qmd(qmd)
        self.assertIn('<span class="pull">une citation en exergue</span>', imported.body)

    def test_toc_needs_at_least_two_h2(self):
        self.page.body = "<h2>Seul titre</h2><p>Texte.</p>"
        self.page.save_revision().publish()
        response = self.client.get(self.page.url)
        self.assertNotContains(response, 'class="blog-toc')

    def test_toc_covers_every_page_with_page_aware_links(self):
        self.page.body = (
            '<h2>Un</h2><p>a</p><hr class="pagebreak"><h2>Deux</h2><p>b</p>'
        )
        self.page.save_revision().publish()
        response = self.client.get(self.page.url)
        self.assertContains(response, 'class="blog-toc')
        self.assertContains(response, 'id="un"')
        self.assertContains(response, 'href="#un"')  # même page : pas de ?page=
        self.assertContains(response, 'href="?page=2#deux"')  # autre page : ?page= présent

    def test_toc_detects_headings_with_draftail_attributes(self):
        # Draftail ajoute data-block-key="…" à tous les titres qu'il enregistre (pas
        # seulement les articles repris de Ghost) : un regex qui n'accepterait que
        # <h2> sans aucun attribut ne détecterait jamais rien en conditions réelles.
        self.page.body = '<h2 data-block-key="zmju9">Un</h2><p>a</p><h2 data-block-key="qaoqu">Deux</h2>'
        self.page.save_revision().publish()
        response = self.client.get(self.page.url)
        self.assertContains(response, 'class="blog-toc')
        self.assertContains(response, 'id="un"')
        self.assertContains(response, 'id="deux"')

    def test_divider_and_pagebreak_round_trip(self):
        self.page.body = '<p>Avant</p><hr><p>Milieu</p><hr class="pagebreak"><p>Après</p>'
        self.page.save_revision().publish()

        qmd = export_blogpost_qmd(self.page)
        self.assertIn("---\n\nMilieu", qmd)
        self.assertIn("{{< pagebreak >}}", qmd)

        imported = import_blogpost_qmd(qmd)
        self.assertIn("<hr", imported.body)
        self.assertIn('class="pagebreak"', imported.body)


class StandardPageMenuTests(TestCase):
    """Sous-pages mises en avant via Page.show_in_menus (case « Afficher dans les
    menus », onglet Promouvoir) — voir cms/templates/cms/standard_page.html."""

    def setUp(self):
        self.fr = Locale.objects.get(language_code="fr")
        self.home = HomePage.objects.get(locale=self.fr)
        self.parent = StandardPage(
            title="Page parente", slug="page-parente-menu",
            body=[{"type": "prose", "value": "<p>Parent.</p>"}],
        )
        self.home.add_child(instance=self.parent)
        self.parent.save_revision().publish()

    def test_only_children_with_show_in_menus_are_listed(self):
        visible = StandardPage(
            title="Enfant visible", slug="enfant-visible", show_in_menus=True,
            body=[{"type": "prose", "value": "<p>Enfant.</p>"}],
        )
        self.parent.add_child(instance=visible)
        visible.save_revision().publish()

        hidden = StandardPage(
            title="Enfant caché", slug="enfant-cache", show_in_menus=False,
            body=[{"type": "prose", "value": "<p>Caché.</p>"}],
        )
        self.parent.add_child(instance=hidden)
        hidden.save_revision().publish()

        response = self.client.get(self.parent.url)
        self.assertContains(response, "Enfant visible")
        self.assertNotContains(response, "Enfant caché")

    def test_no_menu_section_when_no_child_is_flagged(self):
        response = self.client.get(self.parent.url)
        self.assertNotContains(response, 'id="standard-page-menu-title"')


class HeaderContextualMenuTests(TestCase):
    """Sous-menu contextuel du menu principal (core/templates/core/base.html) :
    siblings (page elle-même incluse) et children de la page affichée, parmi ceux
    cochés « Afficher dans les menus » — distinct de la section « Pages liées » de
    StandardPageMenuTests, qui n'apparaît que sur la page elle-même, pas dans
    l'en-tête commun à tout le site."""

    def setUp(self):
        self.fr = Locale.objects.get(language_code="fr")
        self.home = HomePage.objects.get(locale=self.fr)
        self.parent = StandardPage(
            title="Section menu contextuel", slug="section-menu-contextuel",
            body=[{"type": "prose", "value": "<p>P.</p>"}],
        )
        self.home.add_child(instance=self.parent)
        self.parent.save_revision().publish()

    def test_visible_sibling_and_child_appear_hidden_sibling_does_not(self):
        visible_sibling = StandardPage(
            title="Frère visible", slug="frere-visible", show_in_menus=True,
            body=[{"type": "prose", "value": "<p>1</p>"}],
        )
        self.home.add_child(instance=visible_sibling)
        visible_sibling.save_revision().publish()

        hidden_sibling = StandardPage(
            title="Frère caché", slug="frere-cache", show_in_menus=False,
            body=[{"type": "prose", "value": "<p>2</p>"}],
        )
        self.home.add_child(instance=hidden_sibling)
        hidden_sibling.save_revision().publish()

        child = StandardPage(
            title="Sous-page menu", slug="sous-page-menu", show_in_menus=True,
            body=[{"type": "prose", "value": "<p>c</p>"}],
        )
        self.parent.add_child(instance=child)
        child.save_revision().publish()

        response = self.client.get(self.parent.url)
        self.assertContains(response, "Frère visible")
        self.assertNotContains(response, "Frère caché")
        self.assertContains(response, "Sous-page menu")

    def test_does_not_crash_on_a_view_without_a_wagtail_page_in_context(self):
        # core:home (et les autres vues de l'app core) n'a pas de "page" Wagtail dans
        # son contexte — le sous-menu contextuel doit rester silencieusement absent,
        # pas planter le rendu de l'en-tête commun à tout le site.
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)


class StandardPageQmdRoundTripTests(TestCase):
    def setUp(self):
        self.fr = Locale.objects.get(language_code="fr")
        self.home = HomePage.objects.get(locale=self.fr)
        self.page = StandardPage(
            title="Page générique de test", slug="page-generique-de-test",
            body=[{"type": "prose", "value":
                   '<p>Un <strong>paragraphe</strong> avec une <a href="https://example.org">source</a>.</p>'}],
        )
        self.home.add_child(instance=self.page)
        self.page.save_revision().publish()

    def test_export_then_import_updates_the_same_page(self):
        qmd = export_standardpage_qmd(self.page)
        self.assertIn(f"key: {self.page.translation_key}", qmd)
        self.assertIn("lang: fr", qmd)
        self.assertIn(f"parent: {self.home.slug}", qmd)

        imported = import_standardpage_qmd(qmd)

        self.assertEqual(imported.pk, self.page.pk)
        self.assertEqual(StandardPage.objects.filter(translation_key=self.page.translation_key).count(), 1)
        blocks = list(imported.body)
        self.assertEqual([b.block_type for b in blocks], ["prose"])
        self.assertIn("paragraphe", str(blocks[0].value))
        self.assertIn('href="https://example.org"', str(blocks[0].value))

    def test_import_recognizes_a_callout_div_like_contentpage(self):
        # Depuis cms.0030_standardpage_body_streamfield, StandardPage.body partage
        # ContentStreamBlock avec cms.ContentPage : les mêmes divs Pandoc/Quarto
        # (callouts, generic_nesting…) doivent être reconnus, pas seulement de la prose.
        qmd = f"""---
title: Page avec encart
lang: fr
parent: {self.home.slug}
slug: page-avec-encart
---

::: {{.callout-tip}}
Un conseil utile.
:::
"""
        page = import_standardpage_qmd(qmd)
        blocks = list(page.body)
        self.assertEqual([b.block_type for b in blocks], ["callout"])
        self.assertEqual(blocks[0].value["type"], "tip")
        self.assertIn("Un conseil utile", str(blocks[0].value["text"]))

    def test_import_with_unknown_key_creates_a_new_page_under_its_declared_parent(self):
        qmd = (
            "---\n"
            "title: Nouvelle page\n"
            "lang: fr\n"
            f"parent: {self.home.slug}\n"
            "slug: nouvelle-page\n"
            "---\n\n"
            "Un simple paragraphe.\n"
        )
        page = import_standardpage_qmd(qmd)
        self.assertIsNotNone(page.pk)
        self.assertEqual(page.slug, "nouvelle-page")
        self.assertEqual(page.get_parent().specific, self.home)

    def test_import_without_parent_falls_back_to_the_site_home_page(self):
        qmd = (
            "---\n"
            "title: Page sans parent déclaré\n"
            "lang: fr\n"
            "slug: page-sans-parent\n"
            "---\n\n"
            "Un simple paragraphe.\n"
        )
        page = import_standardpage_qmd(qmd)
        self.assertEqual(page.get_parent().specific, self.home)

    def test_import_new_language_creates_a_translation_of_the_existing_key(self):
        Locale.objects.get_or_create(language_code="en")

        qmd = (
            "---\n"
            f"key: {self.page.translation_key}\n"
            "lang: en\n"
            "title: Test page\n"
            "slug: test-page\n"
            "---\n\n"
            "A translated paragraph.\n"
        )
        translated = import_standardpage_qmd(qmd)

        self.assertNotEqual(translated.pk, self.page.pk)
        self.assertEqual(translated.translation_key, self.page.translation_key)
        self.assertEqual(translated.locale.language_code, "en")
        self.assertIn("translated paragraph", str(translated.body[0].value))

    def test_nested_standard_page_round_trips_with_its_parent_slug(self):
        # StandardPage peut s'imbriquer à toute profondeur (parent_page_types) : le
        # frontmatter "parent" doit pointer vers la sous-page réelle, pas systématiquement
        # la racine du site (voir export_standardpage_qmd/import_standardpage_qmd).
        child = StandardPage(title="Sous-page", slug="sous-page", body=[{"type": "prose", "value": "<p>Contenu.</p>"}])
        self.page.add_child(instance=child)
        child.save_revision().publish()

        qmd = export_standardpage_qmd(child)
        self.assertIn(f"parent: {self.page.slug}", qmd)

        reimported = import_standardpage_qmd(qmd)
        self.assertEqual(reimported.pk, child.pk)
        self.assertEqual(reimported.get_parent().specific, self.page)


class PolePageCardsQmdRoundTripTests(TestCase):
    """Aller-retour .qmd des cartes (cms.PolePage.cards, CardBlock) — voir
    cms/qmd.py::_export_cards/_import_cards. Titre en span Pandoc ([texte]{.title} —
    CardBlock.title est un CharBlock, pas du texte enrichi comme .text)."""

    def setUp(self):
        self.fr = Locale.objects.get(language_code="fr")
        self.pole = PolePage.objects.filter(locale=self.fr).first()
        self.pole.cards = [
            {"type": "card", "value": {
                "title": "Prix Alger Hiss pour excellence en service public",
                "text": '<p>Voir <a href="https://example.org">ici</a>.</p>',
            }},
            {"type": "card", "value": {"title": "Deuxième carte", "text": "<p>Un <strong>texte</strong> simple.</p>"}},
        ]
        self.pole.save_revision().publish()

    def test_export_matches_the_documented_syntax(self):
        qmd = export_polepage_qmd(self.pole)
        self.assertIn(f"key: {self.pole.translation_key}", qmd)
        self.assertIn(f"lead: {self.pole.lead}", qmd)
        self.assertIn(f"accent: {self.pole.accent}", qmd)
        self.assertIn(":::::: {.cards}", qmd)
        self.assertIn("::::: {.card}", qmd)
        self.assertIn("[Prix Alger Hiss pour excellence en service public]{.title}", qmd)
        self.assertIn(":::: {.text}", qmd)
        self.assertIn("Voir [ici](https://example.org).", qmd)

    def test_export_then_import_round_trips_both_cards(self):
        qmd = export_polepage_qmd(self.pole)
        imported = import_polepage_qmd(qmd)

        self.assertEqual(imported.pk, self.pole.pk)
        self.assertEqual(imported.accent, self.pole.accent)
        cards = list(imported.cards)
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0].value["title"], "Prix Alger Hiss pour excellence en service public")
        self.assertIn('href="https://example.org"', str(cards[0].value["text"]))
        self.assertEqual(cards[1].value["title"], "Deuxième carte")
        self.assertIn("<strong>texte</strong>", str(cards[1].value["text"]))

    def test_import_with_unknown_key_creates_a_new_pole_under_the_home_page(self):
        home = self.pole.get_parent()
        qmd = (
            "---\n"
            "title: Nouveau pôle\n"
            "lang: fr\n"
            "slug: nouveau-pole\n"
            "accent: gold\n"
            "---\n\n"
            ":::::: {.cards}\n::::::\n"
        )
        page = import_polepage_qmd(qmd)
        self.assertIsNotNone(page.pk)
        self.assertEqual(page.slug, "nouveau-pole")
        self.assertEqual(page.accent, "gold")
        self.assertEqual(page.get_parent().specific, home.specific)

    def test_import_without_explicit_cards_wrapper_is_still_accepted(self):
        # _import_cards est permissif : un fichier .qmd écrit à la main sans le
        # ::: {.cards} englobant reste accepté (cartes de premier niveau directement).
        qmd = f"""---
key: {self.pole.translation_key}
lang: fr
---

::::: {{.card}}

[Carte solitaire]{{.title}}

:::: {{.text}}

Un texte.

::::

:::::
"""
        imported = import_polepage_qmd(qmd)
        cards = list(imported.cards)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].value["title"], "Carte solitaire")


class ProjectPageQmdRoundTripTests(TestCase):
    """Aller-retour .qmd de cms.ProjectPage.body (card/testimonial/gallery/documents) —
    voir cms/qmd.py::_export_project_body/_import_project_body."""

    def setUp(self):
        from wagtail.documents.models import Document
        from wagtail.images.models import Image

        self.fr = Locale.objects.get(language_code="fr")
        self.pole = PolePage.objects.filter(locale=self.fr).first()
        self.image = Image.objects.create(title="Photo", file=ImageFile(BytesIO(_PNG_1X1), name="photo.png"))
        self.document = Document.objects.create(title="Compte-rendu", file=ContentFile(b"contenu", name="cr.pdf"))
        self.page = ProjectPage(
            title="Projet de test", slug="projet-de-test", lead="Un chapeau", location="Paris",
            body=[
                {"type": "card", "value": {"title": "Une carte", "text": "<p>Texte de la carte.</p>"}},
                {"type": "testimonial", "value": {"quote": "Superbe évènement.", "author": "Jean Dupont"}},
                {"type": "gallery", "value": {"caption": "La galerie", "images": [self.image.pk]}},
                {"type": "documents", "value": [
                    {"label": "Compte-rendu", "document": self.document.pk},
                    {"label": "Sans document", "document": None},
                ]},
            ],
        )
        self.pole.add_child(instance=self.page)
        self.page.save_revision().publish()

    def test_export_matches_the_documented_syntax(self):
        qmd = export_projectpage_qmd(self.page)
        self.assertIn(f"key: {self.page.translation_key}", qmd)
        self.assertIn(f"pole: {self.pole.slug}", qmd)
        self.assertIn(":::::: {.card}", qmd)
        self.assertIn("[Une carte]{.title}", qmd)
        self.assertIn(":::::: {.testimonial}", qmd)
        self.assertIn("[Jean Dupont]{.author}", qmd)
        self.assertIn("Superbe évènement.", qmd)
        self.assertIn(":::::: {.gallery}", qmd)
        self.assertIn("[La galerie]{.caption}", qmd)
        self.assertIn(f'"wagtail-image:{self.image.pk}"', qmd)
        self.assertIn(":::::: {.documents}", qmd)
        self.assertIn(f'"wagtail-document:{self.document.pk}"', qmd)
        self.assertIn("- Sans document", qmd)

    def test_export_then_import_round_trips_every_block_type(self):
        qmd = export_projectpage_qmd(self.page)
        imported = import_projectpage_qmd(qmd)

        self.assertEqual(imported.pk, self.page.pk)
        blocks = list(imported.body)
        self.assertEqual([b.block_type for b in blocks], ["card", "testimonial", "gallery", "documents"])

        self.assertEqual(blocks[0].value["title"], "Une carte")
        self.assertIn("Texte de la carte", str(blocks[0].value["text"]))

        self.assertEqual(blocks[1].value["quote"], "Superbe évènement.")
        self.assertEqual(blocks[1].value["author"], "Jean Dupont")

        self.assertEqual(blocks[2].value["caption"], "La galerie")
        gallery_images = list(blocks[2].value["images"])
        self.assertEqual(len(gallery_images), 1)
        self.assertEqual(gallery_images[0].pk, self.image.pk)

        documents = list(blocks[3].value)
        self.assertEqual(documents[0]["label"], "Compte-rendu")
        self.assertEqual(documents[0]["document"].pk, self.document.pk)
        self.assertEqual(documents[1]["label"], "Sans document")
        self.assertIsNone(documents[1]["document"])

    def test_import_with_unknown_key_creates_a_new_project_under_the_declared_pole(self):
        qmd = (
            "---\n"
            "title: Nouveau projet\n"
            "lang: fr\n"
            f"pole: {self.pole.slug}\n"
            "slug: nouveau-projet\n"
            "---\n\n"
            ":::::: {.testimonial}\n\nUn témoignage.\n\n::::::\n"
        )
        page = import_projectpage_qmd(qmd)
        self.assertIsNotNone(page.pk)
        self.assertEqual(page.slug, "nouveau-projet")
        self.assertEqual(page.get_parent().specific, self.pole)


class QmdAdminViewsTests(TestCase):
    """Boutons « Exporter/Importer .qmd » sur l'écran d'édition d'un article (voir
    cms/wagtail_hooks.py : qmd_header_buttons, qmd_export_view, qmd_import_view)."""

    def setUp(self):
        self.fr = Locale.objects.get(language_code="fr")
        self.blog_index = BlogIndexPage.objects.get(locale=self.fr)
        self.page = BlogPostPage(title="Article", slug="article", date=timezone.now(), body="<p>Texte</p>")
        self.blog_index.add_child(instance=self.page)
        self.page.save_revision().publish()

    def test_ordinary_user_is_refused(self):
        # Accès Wagtail admin (/cms/) mais pas membre du groupe « Administration » : la
        # vue elle-même refuse (PermissionDenied) — require_admin_access la convertit en
        # redirection vers l'accueil de l'admin (pas un 403 brut, comportement Wagtail
        # standard : voir wagtail.admin.auth.permission_denied).
        user = get_user_model().objects.create_user("voisine")
        _grant_wagtail_admin_access(user)
        self.client.force_login(user)
        self.assertRedirects(
            self.client.get(reverse("blog_qmd_export", args=[self.page.pk])), reverse("wagtailadmin_home"),
        )
        self.assertRedirects(
            self.client.get(reverse("blog_qmd_import", args=[self.page.pk])), reverse("wagtailadmin_home"),
        )

    def test_administration_group_member_can_export_and_reimport(self):
        admin_user = get_user_model().objects.create_user("admin")
        admin_user.groups.add(Group.objects.get(name="Administration"))
        _grant_wagtail_admin_access(admin_user)
        self.client.force_login(admin_user)

        response = self.client.get(reverse("blog_qmd_export", args=[self.page.pk]))
        self.assertEqual(response.status_code, 200)
        qmd = response.content.decode()
        self.assertIn(f"key: {self.page.translation_key}", qmd)

        upload = BytesIO(qmd.encode("utf-8"))
        upload.name = "article.qmd"
        response = self.client.post(reverse("blog_qmd_import", args=[self.page.pk]), {"qmd_file": upload})
        self.assertRedirects(response, reverse("wagtailadmin_pages:edit", args=[self.page.pk]), fetch_redirect_response=False)
        # Même clé : mise à jour de l'article existant, pas de doublon.
        self.assertEqual(BlogPostPage.objects.filter(translation_key=self.page.translation_key).count(), 1)

    def test_importing_a_file_for_another_key_redirects_to_that_other_page(self):
        other = BlogPostPage(title="Autre article", slug="autre-article", date=timezone.now(), body="<p>Autre</p>")
        self.blog_index.add_child(instance=other)
        other.save_revision().publish()

        admin_user = get_user_model().objects.create_user("admin2")
        admin_user.groups.add(Group.objects.get(name="Administration"))
        _grant_wagtail_admin_access(admin_user)
        self.client.force_login(admin_user)

        qmd = export_blogpost_qmd(other)
        upload = BytesIO(qmd.encode("utf-8"))
        upload.name = "autre-article.qmd"
        # Importé depuis l'écran de `self.page`, mais le fichier porte la clé de `other`.
        response = self.client.post(reverse("blog_qmd_import", args=[self.page.pk]), {"qmd_file": upload})
        self.assertRedirects(response, reverse("wagtailadmin_pages:edit", args=[other.pk]), fetch_redirect_response=False)

    def test_export_import_buttons_appear_in_the_page_listing(self):
        # Superuser (pas juste wagtailadmin.access_admin) : la vue de listing exige en
        # plus les permissions Wagtail par page (voir GroupPagePermission), hors sujet ici.
        admin_user = get_user_model().objects.create_superuser("admin3", "admin3@example.com", "pass12345")
        admin_user.groups.add(Group.objects.get(name="Administration"))
        self.client.force_login(admin_user)

        response = self.client.get(reverse("wagtailadmin_explore", args=[self.blog_index.pk]))
        self.assertContains(response, reverse("blog_qmd_export", args=[self.page.pk]))
        self.assertContains(response, reverse("blog_qmd_import", args=[self.page.pk]))

    def test_export_zip_requires_administration_group(self):
        user = get_user_model().objects.create_user("voisine2")
        _grant_wagtail_admin_access(user)
        self.client.force_login(user)
        self.assertRedirects(
            self.client.get(reverse("blog_qmd_export_zip")), reverse("wagtailadmin_home"),
        )

    def test_export_zip_bundles_every_article_and_its_media(self):
        import zipfile

        from wagtail.images.models import Image

        image = Image.objects.create(title="Photo", file=ImageFile(BytesIO(_PNG_1X1), name="photo.png"))
        self.page.body = f'<embed embedtype="image" id="{image.pk}" format="fullwidth" alt="Une photo"/>'
        self.page.save_revision().publish()

        admin_user = get_user_model().objects.create_user("admin4")
        admin_user.groups.add(Group.objects.get(name="Administration"))
        _grant_wagtail_admin_access(admin_user)
        self.client.force_login(admin_user)

        response = self.client.get(reverse("blog_qmd_export_zip"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        zf = zipfile.ZipFile(BytesIO(response.content))
        names = zf.namelist()
        self.assertIn("fr/article.qmd", names)
        self.assertTrue(any(n.startswith(f"media/images/{image.pk}-") for n in names))
        # Le .qmd du zip référence bien un chemin local (pas une URL) pour cette image.
        qmd_in_zip = zf.read("fr/article.qmd").decode()
        self.assertIn(f'(media/images/{image.pk}-', qmd_in_zip)
        self.assertIn(f'"wagtail-image:{image.pk}:fullwidth"', qmd_in_zip)


class ImportGhostPagesTests(TestCase):
    def setUp(self):
        self.fr = Locale.get_default()

    def _export(self, tmp):
        import json
        chemin = tmp / "ghost.json"
        html = (
            '<p>Bonjour <a href="__GHOST_URL__/gazette-2">suite</a></p>'
            '<figure class="kg-card kg-bookmark-card"><a class="kg-bookmark-container" href="https://x.example/">'
            '<div class="kg-bookmark-title">Un titre</div></a></figure>'
            '<figure><img src="__GHOST_URL__/content/images/size/w600/2023/05/a.jpg" alt=""></figure><script>x()</script>'
        )
        posts = [
            {"slug": "gazette-1", "title": "Gazette Voisine #1", "status": "published", "published_at": "2021-07-28T10:00:00.000Z",
             "html": html, "custom_excerpt": None},
            {"slug": "brouillon", "title": "Brouillon", "status": "draft", "published_at": None, "html": "", "custom_excerpt": None},
        ]
        chemin.write_text(json.dumps({"db": [{"data": {"posts": posts}}]}), encoding="utf-8")
        return chemin

    def test_pages_are_imported_as_drafts_once(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as d:
            export = self._export(Path(d))
            call_command("import_ghost_pages", str(export), "--slugs", "gazette-1,brouillon", stdout=StringIO(), stderr=StringIO())
            call_command("import_ghost_pages", str(export), "--slugs", "gazette-1", stdout=StringIO())
        page = BlogPostPage.objects.get(slug="gazette-1")
        self.assertFalse(page.live)
        self.assertEqual(BlogPostPage.objects.filter(slug="gazette-1").count(), 1)
        self.assertFalse(BlogPostPage.objects.filter(slug="brouillon").exists())
        self.assertEqual(page.date.year, 2021)
        self.assertIn('href="/fr/blog/gazette-2/"', page.body)
        self.assertIn('<a href="https://x.example/">Un titre</a>', page.body)
        self.assertIn("/ghost-import/images/2023/05/a.jpg", page.body)
        self.assertNotIn("script", page.body.replace("&lt;", ""))
        self.assertNotIn("kg-", page.body)


class ImportAncienAssociationTests(TestCase):
    def test_association_section_is_imported_as_drafts_with_hierarchy(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        from core.legacy import equivalent_association
        fr = Locale.get_default()
        if not AssociationPage.objects.filter(locale=fr).exists():
            HomePage.objects.get(locale=fr).add_child(instance=AssociationPage(title="Association", slug="grandsvoisins"))
        base = "/wwwlesgrandsvoisinscom/association/"

        def page(chemin, slug, titre, corps):
            return {"type": "page", "url_path": base + chemin, "slug": slug, "title": titre,
                    "contenu": {"title": titre, "body": json.dumps([{"type": "paragraph", "value": corps}]),
                                "search_description": ""}}
        lignes = [
            page("", "association", "Association", "<p>racine</p>"),
            page("conseils-des-voisins/", "conseils-des-voisins", "Conseils", '<p data-block-key="x">Texte <a href="https://old.lesgrandsvoisins.com/">a</a></p>'),
            page("conseils-des-voisins/27/", "27", "27e Conseil", "<h1>Titre</h1><p>a<br>b</p><script>x()</script>"),
        ]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "contenu.jsonl"
            f.write_text("\n".join(json.dumps(x) for x in lignes), encoding="utf-8")
            out = StringIO()
            call_command("import_ancien_association", str(f), stdout=out)
            call_command("import_ancien_association", str(f), stdout=out)
        racine = AssociationPage.objects.get(locale=fr)
        conseils = racine.get_children().get(slug="conseils-des-voisins")
        trente = conseils.get_children().get(slug="27").specific
        self.assertFalse(conseils.live)
        self.assertEqual(StandardPage.objects.filter(slug="27").count(), 1)  # pas de doublon à la relance
        html = str(trente.body)
        self.assertIn("<h2>Titre</h2>", html)
        self.assertIn("a<br/>b", html)  # balise vide fermée : sinon l'éditeur (Draftail) plante à l'ouverture
        self.assertNotIn("script", html)
        call_command("import_ancien_association", str(f), "--refaire", stdout=out) if f.exists() else None
        self.assertIsNone(equivalent_association(["conseils-des-voisins", "27"]))  # brouillon : pas de redirection
        trente.get_latest_revision().publish()
        conseils.get_latest_revision().publish()
        self.assertTrue(equivalent_association(["conseils-des-voisins", "27"]).endswith("/27/"))


class ImportMediasAncienSiteTests(TestCase):
    def test_images_and_documents_are_imported_once_and_linked(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        from django.test import override_settings
        from wagtail.documents import get_document_model
        from wagtail.images import get_image_model

        from core.management.commands.reecrire_liens import cible_vieux_site
        with tempfile.TemporaryDirectory() as media, tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp) / "old-import"
            (racine / "original_images").mkdir(parents=True)
            (racine / "documents").mkdir()
            (racine / "original_images" / "photo.png").write_bytes(_PNG_1X1)
            (racine / "original_images" / "logo.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>')
            (racine / "documents" / "statuts.pdf").write_bytes(b"%PDF-1.4 test")
            export = Path(tmp) / "contenu.jsonl"
            export.write_text("\n".join(json.dumps(x) for x in [
                {"type": "image", "id": 7, "titre": "Photo", "fichier": "photo.png"},
                {"type": "image", "id": 8, "titre": "Logo", "fichier": "logo.svg"},
                {"type": "image", "id": 9, "titre": "Manquante", "fichier": "absente.jpg"},
                {"type": "document", "id": 3, "titre": "Statuts", "fichier": "statuts.pdf"},
            ]), encoding="utf-8")
            with override_settings(MEDIA_ROOT=media):
                out = StringIO()
                call_command("import_medias_ancien_site", str(export), "--dossier", str(racine), stdout=out)
                call_command("import_medias_ancien_site", str(export), "--dossier", str(racine), stdout=out)
                self.assertEqual(get_image_model().objects.count(), 2)  # photo.png et logo.svg (SVG autorisé par réglage)
                self.assertEqual(get_document_model().objects.count(), 1)
                self.assertIn("absente.jpg", out.getvalue())
                doc = get_document_model().objects.get()
                self.assertEqual(cible_vieux_site("/documents/3/statuts.pdf"), doc.url)


class CompleterImagesEntetesTests(TestCase):
    def test_missing_header_images_are_filled_but_existing_ones_kept(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        from django.test import override_settings
        from wagtail.images import get_image_model
        fr = Locale.get_default()
        index = BlogIndexPage.objects.get(locale=fr)
        sans = index.add_child(instance=BlogPostPage(title="Sans", slug="sans", date=timezone.now()))
        with tempfile.TemporaryDirectory() as media, tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "images" / "2023").mkdir(parents=True)
            (Path(tmp) / "images" / "2023" / "une.png").write_bytes(_PNG_1X1)
            export = Path(tmp) / "ghost.json"
            export.write_text(json.dumps({"db": [{"data": {"posts": [
                {"slug": "sans", "status": "published", "feature_image": "__GHOST_URL__/content/images/2023/une.png"},
                {"slug": "sans2", "status": "published", "feature_image": "__GHOST_URL__/content/images/2023/absente.png"},
            ]}}]}), encoding="utf-8")
            with override_settings(MEDIA_ROOT=media):
                out = StringIO()
                call_command("completer_images_entetes", "--ghost", str(export), "--dossier", tmp, stdout=out)
                call_command("completer_images_entetes", "--ghost", str(export), "--dossier", tmp, stdout=out)
                sans.refresh_from_db()
                self.assertIsNotNone(sans.featured_image_id)
                self.assertEqual(get_image_model().objects.count(), 1)  # pas de doublon à la relance

    def test_unreadable_image_is_reported_not_fatal(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        from django.test import override_settings
        fr = Locale.get_default()
        index = BlogIndexPage.objects.get(locale=fr)
        index.add_child(instance=BlogPostPage(title="Cassée", slug="cassee", date=timezone.now()))
        with tempfile.TemporaryDirectory() as media, tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "images").mkdir()
            (Path(tmp) / "images" / "cassee.png").write_bytes(b"pas une image")
            export = Path(tmp) / "ghost.json"
            export.write_text(json.dumps({"db": [{"data": {"posts": [
                {"slug": "cassee", "status": "published", "feature_image": "__GHOST_URL__/content/images/cassee.png"}]}}]}),
                encoding="utf-8")
            with override_settings(MEDIA_ROOT=media):
                out = StringIO()
                call_command("completer_images_entetes", "--ghost", str(export), "--dossier", tmp, stdout=out)
        self.assertIn("illisible", out.getvalue())


class FusionnerDoublonsMediasTests(TestCase):
    def test_only_unused_identical_copies_are_deleted(self):
        import tempfile

        from django.core.management import call_command
        from django.test import override_settings
        from wagtail.images import get_image_model
        fr = Locale.get_default()
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            Image = get_image_model()
            autre = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
            a = Image.objects.create(title="a", file=ImageFile(BytesIO(_PNG_1X1), name="a.png"))
            b = Image.objects.create(title="a", file=ImageFile(BytesIO(_PNG_1X1), name="a.png"))
            c = Image.objects.create(title="a", file=ImageFile(BytesIO(_PNG_1X1), name="a.png"))
            autre_image = Image.objects.create(title="a", file=ImageFile(BytesIO(autre), name="b.png"))
            index = BlogIndexPage.objects.get(locale=fr)
            index.add_child(instance=BlogPostPage(title="Utilise b", slug="utilise-b", date=timezone.now(), featured_image=b))
            out = StringIO()
            call_command("fusionner_doublons_medias", stdout=out)  # simulation
            self.assertEqual(Image.objects.count(), 4)
            call_command("fusionner_doublons_medias", "--appliquer", stdout=out)
            restantes = set(Image.objects.values_list("pk", flat=True))
        self.assertIn(b.pk, restantes)            # la copie utilisée est gardée
        self.assertNotIn(a.pk, restantes)         # les copies inutilisées identiques sont supprimées
        self.assertNotIn(c.pk, restantes)
        self.assertIn(autre_image.pk, restantes)  # contenu différent : jamais touchée


class CompleterDescriptionsTests(TestCase):
    def test_fills_missing_descriptions_only(self):
        from django.core.management import call_command
        fr = Locale.get_default()
        index = BlogIndexPage.objects.get(locale=fr)
        texte = "<p>" + "Un long texte de présentation du billet. " * 8 + "</p>"
        a = index.add_child(instance=BlogPostPage(title="Sans", slug="sans-desc", date=timezone.now(), body=texte))
        a.save_revision().publish()
        b = index.add_child(instance=BlogPostPage(title="Avec", slug="avec-desc", date=timezone.now(), body=texte,
                                                  search_description="Déjà là"))
        b.save_revision().publish()
        out = StringIO()
        call_command("completer_descriptions", stdout=out)  # simulation
        a.refresh_from_db()
        self.assertEqual(a.search_description, "")
        call_command("completer_descriptions", "--appliquer", stdout=out)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertTrue(a.search_description.startswith("Un long texte de présentation"))
        self.assertLessEqual(len(a.search_description), 160)
        self.assertEqual(b.search_description, "Déjà là")


    def test_streamfield_text_has_no_field_names_or_entities(self):
        from django.core.management import call_command
        from .models import AssociationPage
        fr = Locale.get_default()
        racine = AssociationPage.objects.filter(locale=fr).first() or HomePage.objects.get(locale=fr).add_child(
            instance=AssociationPage(title="Association", slug="grandsvoisins"))
        racine.lead = ""
        racine.body = json.dumps([{"type": "card", "value": {"title": "Notre raison d'être", "text": "<p>Une association de voisins &amp; d&#x27;amis qui partagent leurs outils numériques ensemble.</p>"}}])
        racine.save_revision().publish()
        racine.refresh_from_db()
        racine.search_description = ""
        racine.save()
        out = StringIO()
        call_command("completer_descriptions", stdout=out)
        sortie = out.getvalue()
        self.assertIn("Une association de voisins & d'amis", sortie)
        self.assertNotIn("title", sortie)
        self.assertNotIn("&#x27;", sortie)


class EtiquettesGhostTests(TestCase):
    """rattacher_etiquettes_ghost : étiquettes publiques de Ghost rattachées aux articles déjà importés."""

    def test_rattachement(self):
        import json
        import tempfile
        from io import StringIO
        from django.core.management import call_command
        from core.models import Tag

        fr = Locale.objects.get(language_code="fr")
        blog = BlogIndexPage.objects.get(locale=fr)
        author = Author.objects.create(name="Voisine", locale=fr)
        Tag.objects.create(name="Conseils", slug="les-conseils")  # même nom, autre adresse : réutilisée, pas de doublon
        page = BlogPostPage(title="A", slug="a", date=timezone.now(), author=author, excerpt="x", body="<p>x</p>")
        blog.add_child(instance=page)
        export = {"db": [{"data": {
            "tags": [{"id": "t1", "slug": "conseils", "name": "Conseils", "visibility": "public"},
                     {"id": "t2", "slug": "hash-import", "name": "#import", "visibility": "internal"}],
            "posts": [{"id": "p1", "slug": "a", "status": "published"}, {"id": "p2", "slug": "absent", "status": "published"}],
            "posts_tags": [{"post_id": "p1", "tag_id": "t1"}, {"post_id": "p1", "tag_id": "t2"}, {"post_id": "p2", "tag_id": "t1"}],
        }}]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(export, f)
        out = StringIO()
        call_command("rattacher_etiquettes_ghost", "--fichier", f.name, stdout=out)  # simulation
        self.assertFalse(page.tags.exists())
        self.assertIn("1 étiquette(s) à rattacher", out.getvalue())
        call_command("rattacher_etiquettes_ghost", "--fichier", f.name, "--appliquer", stdout=out)
        self.assertEqual(list(page.tags.values_list("slug", flat=True)), ["les-conseils"])  # l'interne est ignorée
        self.assertEqual(Tag.objects.filter(name__iexact="conseils").count(), 1)  # pas de doublon
        out = StringIO()
        call_command("rattacher_etiquettes_ghost", "--fichier", f.name, stdout=out)
        self.assertIn("0 étiquette(s)", out.getvalue())  # idempotent


class EtiquettesDansWagtailTests(TestCase):
    def test_creer_une_etiquette_depuis_l_editeur(self):
        from django.contrib.auth import get_user_model
        from core.models import Tag

        self.client.force_login(get_user_model().objects.create_superuser("root", "r@example.org", "pw"))
        self.assertEqual(self.client.get("/fr/cms/snippets/core/tag/").status_code, 200)
        self.assertEqual(self.client.get("/fr/cms/snippets/core/tag/add/").status_code, 200)
        r = self.client.post("/fr/cms/snippets/core/tag/add/", {"name_fr": "Nouvelle idée", "slug": "nouvelle-idee"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Tag.objects.filter(slug="nouvelle-idee").exists())


class CompterHoteTests(TestCase):
    def test_compte_sans_rien_modifier(self):
        from django.core.management import call_command
        from wagtail.models import Site

        Site.objects.create(hostname="essai.example.org", site_name="voir new.lesgrandsvoisins.com et NEW.lesgrandsvoisins.com", root_page=Site.objects.first().root_page)
        sortie = StringIO()
        call_command("compter_hote", stdout=sortie)
        self.assertIn("Contenu en service : 2 occurrence(s)", sortie.getvalue())
        self.assertIn("wagtailcore.site.site_name : 2 dans 1 ligne(s)", sortie.getvalue())
        self.assertTrue(Site.objects.filter(site_name__startswith="voir new.").exists())

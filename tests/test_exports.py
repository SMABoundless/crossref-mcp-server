"""RIS and BibTeX exports. Offline: every reply is canned."""

import pathlib
import re
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from crossref_mcp_server import server  # noqa: E402


def work(**fields):
    """A made-up article; keyword names use _ for CrossRef's -."""
    item = {
        "type": "journal-article",
        "title": ["A sample title"],
        "author": [{"family": "Smith", "given": "Jane"}],
        "published": {"date-parts": [[2020, 3]]},
        "DOI": "10.5555/sample",
    }
    item.update({name.replace("_", "-"): value for name, value in fields.items()})
    return item


def ris(item, tag):
    """The values of one tag in a work's RIS."""
    return re.findall(rf"^{tag}  - (.*)$", server._work_to_ris(item), re.M)


def bibtex(item, field):
    """The value of one field in a work's BibTeX, or None."""
    found = re.search(rf"^  {field} = \{{(.*)\}},$", server._work_to_bibtex(item), re.M)
    return found[1] if found else None


def braces_pair_up(text):
    """BibTeX's own count: every brace, whatever stands before it."""
    depth = 0
    for c in text:
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


class TextTest(unittest.TestCase):
    def test_every_ris_line_starts_with_a_tag(self):
        # RIS is read line by line: a line break in an abstract corrupted the record
        item = work(
            title=["A title\n  on two lines"],
            abstract="<jats:title>Abstract</jats:title>\n<jats:p>First.</jats:p>\n\n<jats:p>Second.</jats:p>",
            publisher="A\npublisher",
        )
        for line in server._work_to_ris(item).splitlines():
            self.assertRegex(line, r"^[A-Z][A-Z0-9]  - ")
        self.assertEqual(ris(item, "TI"), ["A title on two lines"])
        self.assertEqual(ris(item, "AB"), ["Abstract First. Second."])

    def test_tags_and_entities_are_not_exported(self):
        item = work(title=["CO<sub>2</sub> in <i>E. coli</i> &lt;i&gt;twice&lt;/i&gt;"], container_title=["Food &amp;amp; Function"])
        self.assertEqual(ris(item, "TI"), ["CO2 in E. coli twice"])
        self.assertEqual(ris(item, "JO"), ["Food & Function"])
        self.assertEqual(bibtex(item, "journal"), r"Food \& Function")

    def test_paragraph_tags_written_as_entities(self):
        item = work(abstract="&lt;p&gt;First.&lt;/p&gt;&lt;p&gt;Second.&lt;/p&gt;")
        self.assertEqual(ris(item, "AB"), ["First. Second."])

    def test_less_than_and_more_than_signs_are_text(self):
        for title in ("p < 0.05 and x > 3", "p &lt; 0.05 and x &gt; 3", "a&lt;b and c&gt;d"):
            with self.subTest(title=title):
                self.assertEqual(ris(work(title=[title]), "TI"), [server.html.unescape(title)])

    def test_bibtex_special_characters_are_escaped(self):
        item = work(title=["50% of R&D_x costs $5 {or #1} ~ ^ \\"])
        self.assertEqual(
            bibtex(item, "title"),
            r"50\% of R\&D\_x costs \$5 \{or \#1\} \textasciitilde{} \textasciicircum{} \textbackslash{}",
        )

    def test_page_ranges(self):
        for page, expected in (("12-34", "12--34"), ("e1-e9", "e1--e9"), ("7", "7"), ("1-2-3", "1-2-3")):
            with self.subTest(page=page):
                self.assertEqual(bibtex(work(page=page), "pages"), expected)


class NameTest(unittest.TestCase):
    def check(self, person, ris_name, bibtex_name):
        item = work(author=[person])
        self.assertEqual(ris(item, "AU"), [ris_name])
        self.assertEqual(bibtex(item, "author"), bibtex_name)

    def test_a_person(self):
        self.check({"family": "van Gogh", "given": "Vincent"}, "van Gogh, Vincent", "van Gogh, Vincent")

    def test_a_suffix_goes_where_each_format_wants_it(self):
        self.check({"family": "Jack", "given": "C. R.", "suffix": "Jr."}, "Jack, C. R., Jr.", "Jack, Jr., C. R.")
        self.check({"family": "Jack, Jr.", "given": "C. R."}, "Jack, C. R., Jr.", "Jack, Jr., C. R.")

    def test_a_group_is_kept_whole(self):
        # Groups have a name and no family name; they were left out
        self.check({"name": "Health and Safety Group"}, "Health and Safety Group", "{Health and Safety Group}")

    def test_a_whole_name_in_the_family_field(self):
        # Some publishers put a person's whole name there. Braced, BibTeX could not split it.
        self.check({"family": "Dunya S. Elik"}, "Dunya S. Elik", "Dunya S. Elik")
        self.check({"family": "Hassan Issa Abdul Kareem", "sequence": "first"}, "Hassan Issa Abdul Kareem", "Hassan Issa Abdul Kareem")
        # A group there is still kept whole
        self.check({"family": "HOPE Study Group"}, "HOPE Study Group", "{HOPE Study Group}")
        self.check({"family": "Studyvin Teamster"}, "Studyvin Teamster", "Studyvin Teamster")

    def test_a_single_name(self):
        self.check({"family": "Pooja"}, "Pooja", "Pooja")
        self.check({"given": "Pooja"}, "Pooja", "Pooja")

    def test_authors_keep_their_order(self):
        item = work(author=[{"name": "HOPE Consortium"}, {"family": "Smith", "given": "Jane"}, {"sequence": "additional"}])
        self.assertEqual(ris(item, "AU"), ["HOPE Consortium", "Smith, Jane"])
        self.assertEqual(bibtex(item, "author"), "{HOPE Consortium} and Smith, Jane")


class EditorTest(unittest.TestCase):
    EDITOR = [{"family": "Jones", "given": "Al"}]

    def test_an_edited_book_has_its_editors(self):
        item = work(type="edited-book", author=[], editor=self.EDITOR)
        self.assertEqual(ris(item, "TY"), ["EDBOOK"])
        self.assertEqual(ris(item, "AU"), ["Jones, Al"])  # RIS: the AU of an EDBOOK is its editor
        self.assertEqual(bibtex(item, "editor"), "Jones, Al")
        self.assertTrue(server._work_to_bibtex(item).startswith("@book{Jones2020,"))

    def test_editors_beside_authors(self):
        for work_type, tag in (("book", "A3"), ("book-chapter", "A2")):
            with self.subTest(work_type=work_type):
                item = work(type=work_type, editor=self.EDITOR)
                self.assertEqual(ris(item, "AU"), ["Smith, Jane"])
                self.assertEqual(ris(item, tag), ["Jones, Al"])
                self.assertEqual(bibtex(item, "editor"), "Jones, Al")


class ExportToolTest(unittest.TestCase):
    def setUp(self):
        server._last_results = []

    tearDown = setUp

    def keys(self, items):
        server._last_results = items
        return re.findall(r"^@\w+\{(.*),$", server.crossref_export_bibtex(), re.M)

    def test_no_two_entries_share_a_key(self):
        smith_a = {"family": "SMITH", "given": "A."}
        self.assertEqual(
            self.keys([work(), work(), work(author=[smith_a]), work(author=[])]),
            ["Smith2020", "Smith2020a", "SMITH2020b", "Unknown2020"],
        )
        keys = self.keys([work()] * 60)
        self.assertEqual(len({k.lower() for k in keys}), 60)
        self.assertEqual(keys[26:29], ["Smith2020z", "Smith2020aa", "Smith2020ab"])

    def test_keys_are_plain_letters_and_digits(self):
        for author, key in (
            ({"family": "Müller-Østergård"}, "MullerOstergard2020"),
            ({"name": "HOPE Consortium"}, "HOPEConsortium2020"),
            ({"family": "王"}, "Unknown2020"),
        ):
            with self.subTest(author=author):
                self.assertEqual(self.keys([work(author=[author])]), [key])

    def test_a_failed_request_leaves_nothing_to_export(self):
        # The previous results used to stay, and were exported as if they were the new ones
        for search in (
            lambda: server.crossref_search("x"),
            lambda: server.crossref_title_search("x"),
            lambda: server.crossref_author_search("x"),
            lambda: server.crossref_doi_lookup("10.5555/x"),
            lambda: server.crossref_journal_works("1234-5678"),
        ):
            server._last_results = [work()]
            with mock.patch.object(server, "_request", side_effect=RuntimeError("down")):
                self.assertIn("down", search())
            self.assertIn("No recent search results", server.crossref_export_ris())
            self.assertIn("No recent search results", server.crossref_export_bibtex())

    def test_a_search_can_be_exported(self):
        reply = {"message": {"total-results": 1, "items": [work()]}}
        with mock.patch.object(server, "_request", return_value=reply):
            server.crossref_search("x")
        self.assertIn("RIS Export (1 records)", server.crossref_export_ris())


class CopiesTest(unittest.TestCase):
    def test_the_two_copies_of_the_server_are_the_same(self):
        # server.py at the root is what the README's setup runs; the package is what PyPI installs
        self.assertEqual(
            (ROOT / "server.py").read_text(encoding="utf-8"),
            (ROOT / "src" / "crossref_mcp_server" / "server.py").read_text(encoding="utf-8"),
        )


class BraceTest(unittest.TestCase):
    def test_a_brace_without_its_partner_cannot_break_the_file(self):
        # BibTeX counts braces even after a backslash, so "\{" alone left the field open
        for text, written in (
            ("evidence {Ministry, 2004) shows", r"evidence \textbraceleft{}Ministry, 2004) shows"),
            ("a } b", r"a \textbraceright{} b"),
            ("a } b { c", r"a \textbraceright{} b \textbraceleft{} c"),
            ("{a {b} c", r"\textbraceleft{}a \{b\} c"),
            ("a {b} c", r"a \{b\} c"),
        ):
            self.assertEqual(server._bibtex_escape(text), written)
        used = set()
        works = [work(title=["What the evidence {Ministry, 2004) shows"]), work(title=["The next one"], DOI="10.5555/next")]
        text = "\n\n".join(server._work_to_bibtex(w, used) for w in works)
        self.assertIn(r"What the evidence \textbraceleft{}Ministry, 2004) shows", text)
        self.assertTrue(braces_pair_up(text), "every brace in the file has its partner")
        self.assertEqual(text.count("\n@"), 1)


    def test_a_doi_is_written_as_it_stands_except_a_brace_without_its_partner(self):
        # LaTeX packages read these fields as they are, so "_", "%", "#" and "&" must not gain a backslash
        for text, written in (
            ("10.1007/978-3-030-12345-6_7", "10.1007/978-3-030-12345-6_7"),
            ("https://example.org/a_b?x=1&y=50%25#top", "https://example.org/a_b?x=1&y=50%25#top"),
            ("10.1000/a{b}c", "10.1000/a{b}c"),
            # BibTeX counts the braces all the same; one with no partner is written the way a web address writes it
            ("10.1000/a{b", "10.1000/a%7Bb"),
            ("10.1000/a}b{c", "10.1000/a%7Db%7Bc"),
        ):
            self.assertEqual(server._bibtex_verbatim(text), written)
        used = set()
        works = [work(DOI="10.1000/a{b_c"), work(DOI="10.5555/next_one")]
        text = "\n\n".join(server._work_to_bibtex(w, used) for w in works)
        self.assertIn("  doi = {10.1000/a%7Bb_c},", text)
        self.assertIn("  url = {https://doi.org/10.1000/a%7Bb_c},", text)
        self.assertIn("  doi = {10.5555/next_one},", text)
        self.assertTrue(braces_pair_up(text), "every brace in the file has its partner")

if __name__ == "__main__":
    unittest.main()

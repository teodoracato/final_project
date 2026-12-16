import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.annotation import Annotation
from app.parsers.clinvar_parser import (
    SIMPLIFIED_COLUMNS,
    Assembly,
    ClinvarEntry,
    iter_clinvar_entries,
    normalize_significance,
)
from app.repositories.analysis_repository import VariantKey
from app.services.analysis_service import add_entries, match_key, match_variants

# Six variants: the chr2 line has two ALT alleles; chrM and chr3 have no AF; chr3 is ref-only.
VCF = "\n".join(
    [
        "##fileformat=VCFv4.2",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO",
        "chr1\t100\trs1\tA\tG\t50\tPASS\tAF=0.05",
        "chr1\t200\t.\tC\tT\t150\tPASS\tAF=0.5",
        "chr2\t300\t.\tG\tA,C\t200\tPASS\tAF=0.25,1.0",
        "chrM\t400\t.\tT\tC\t10\t.\t.",
        "chr3\t500\t.\tA\t.\t99\t.\t.",
    ]
)


def clinvar_row(allele_id, gene, significance, assembly, chrom, pos, ref, alt) -> str:
    fields = [allele_id, "snv", "name", gene, significance, "-", assembly, chrom, pos, pos]
    return "\t".join(str(f) for f in [*fields, ref, alt])


CLINVAR = "\n".join(
    [
        "\t".join(SIMPLIFIED_COLUMNS),
        clinvar_row(1, "BRCA1", "Pathogenic", "GRCh38", "1", 100, "A", "G"),
        clinvar_row(2, "BRCA1", "Likely pathogenic", "GRCh38", "1", 200, "C", "T"),
        clinvar_row(3, "TP53", "Benign", "GRCh38", "2", 300, "G", "A"),
        clinvar_row(4, "MT-ND1", "Uncertain significance", "GRCh38", "MT", 400, "T", "C"),
        clinvar_row(5, "BRCA1", "Pathogenic", "GRCh37", "1", 100, "A", "G"),  # other build
        clinvar_row(6, "TP53", "Pathogenic", "GRCh38", "2", 300, "G", "T"),  # ALT not in VCF
    ]
)


async def setup_vcf(client: AsyncClient, *annotation_files: str, vcf: str = VCF) -> int:
    """Create a project with the annotation files and a VCF file (the one above by default).

    Returns the VCF id.
    """
    response = await client.post("/projects/", json={"name": "Analysis project"})
    project_id = response.json()["id"]
    for index, content in enumerate(annotation_files):
        files = {"file": (f"clinvar{index}.tsv", content.encode())}
        response = await client.post(f"/projects/{project_id}/annotation/", files=files)
        assert response.status_code == 201
    response = await client.post(
        f"/projects/{project_id}/vcf/", files={"file": ("calls.vcf", vcf.encode())}
    )
    assert response.status_code == 201
    return response.json()["id"]


async def annotated_vcf(client: AsyncClient) -> int:
    vcf_id = await setup_vcf(client, CLINVAR)
    response = await client.post(f"/analysis/{vcf_id}/annotate")
    assert response.status_code == 200
    return vcf_id


def positions(response) -> list[int]:
    return [variant["pos"] for variant in response.json()]


# --- pure functions -------------------------------------------------------------------------


def test_match_key_normalizes_chromosome_and_case():
    assert match_key("chr1", 5, "a", "g") == match_key("1", 5, "A", "G") == ("1", 5, "A", "G")
    assert match_key("chrM", 5, "A", "G")[0] == "MT"
    assert match_key("MT", 5, "A", "G")[0] == "MT"


def test_add_entries_keeps_first_entry_of_a_file_per_key():
    lookup = {}
    first = ClinvarEntry("1", 100, "A", "G", "BRCA1", "Pathogenic")
    duplicate = ClinvarEntry("chr1", 100, "A", "G", "OTHER", "Benign")

    assert add_entries(lookup, 1, [first, duplicate]) == 1
    assert add_entries(lookup, 2, [duplicate]) == 1  # another file may annotate it too

    hits = lookup[("1", 100, "A", "G")]
    assert [(h.annotation_file_id, h.gene) for h in hits] == [(1, "BRCA1"), (2, "OTHER")]


def test_match_variants_returns_one_annotation_per_known_variant():
    lookup = {}
    add_entries(lookup, 7, [ClinvarEntry("1", 100, "A", "G", "BRCA1", "Pathogenic")])
    keys = [VariantKey(1, "chr1", 100, "A", "G"), VariantKey(2, "chr1", 100, "A", "T")]

    rows = match_variants(keys, lookup)

    assert [(r.variant_id, r.annotation_file_id, r.gene) for r in rows] == [(1, 7, "BRCA1")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Likely pathogenic", "Likely_pathogenic"),
        ("Pathogenic/Likely pathogenic", "Pathogenic/Likely_pathogenic"),
        ("  Benign ", "Benign"),
        ("na", None),
        ("-", None),
        ("", None),
    ],
)
def test_normalize_significance(raw, expected):
    assert normalize_significance(raw) == expected


def test_iter_entries_filters_by_assembly_and_skips_unusable_alleles():
    text = CLINVAR + "\n" + clinvar_row(7, "X", "Benign", "GRCh38", "1", 900, "na", "na")

    grch38 = list(iter_clinvar_entries(text, Assembly.GRCH38))
    grch37 = list(iter_clinvar_entries(text, Assembly.GRCH37))

    assert len(grch38) == 5  # rows 1, 2, 3, 4 and 6; row 7 has no alleles
    assert grch38[1] == ClinvarEntry("1", 200, "C", "T", "BRCA1", "Likely_pathogenic")
    assert [(e.pos, e.gene) for e in grch37] == [(100, "BRCA1")]


def test_iter_entries_full_format_uses_position_vcf():
    columns = ["AlleleID", "GeneSymbol", "ClinicalSignificance", "Assembly", "Chromosome"]
    columns += ["Start", "Stop", "PositionVCF", "ReferenceAlleleVCF", "AlternateAlleleVCF"]
    columns += [f"Extra{i}" for i in range(32 - len(columns))]
    # Start is the HGVS position (101), PositionVCF the VCF one (100): only PositionVCF matches.
    row = ["1", "GENE", "Pathogenic", "GRCh38", "7", "101", "103", "100", "CAT", "C"]
    row += ["x"] * (32 - len(row))
    text = "#" + "\t".join(columns) + "\n" + "\t".join(row)

    [entry] = iter_clinvar_entries(text, Assembly.GRCH38)

    assert (entry.chrom, entry.pos, entry.ref, entry.alt) == ("7", 100, "CAT", "C")


def test_iter_entries_full_format_without_vcf_columns_yields_nothing():
    columns = ["AlleleID", "Chromosome", "Start", "Stop"] + [f"Extra{i}" for i in range(30)]
    text = "#" + "\t".join(columns) + "\n" + "\t".join(["1", "1", "5", "5"] + ["x"] * 30)

    assert list(iter_clinvar_entries(text, Assembly.GRCH38)) == []


# --- POST /analysis/{vcf_id}/annotate -------------------------------------------------------


async def test_annotate_counts(client: AsyncClient):
    vcf_id = await setup_vcf(client, CLINVAR)

    response = await client.post(f"/analysis/{vcf_id}/annotate")

    assert response.status_code == 200
    assert response.json() == {
        "vcf_file_id": vcf_id,
        "assembly": "GRCh38",
        "annotation_files": 1,
        "entries": 5,
        "annotations": 4,
        "annotated_variants": 4,
    }


async def test_annotate_with_grch37_matches_only_grch37_rows(client: AsyncClient):
    vcf_id = await setup_vcf(client, CLINVAR)

    response = await client.post(f"/analysis/{vcf_id}/annotate", params={"assembly": "GRCh37"})

    assert response.json()["annotations"] == 1


async def test_annotate_twice_replaces_instead_of_duplicating(
    client: AsyncClient, session: AsyncSession
):
    vcf_id = await setup_vcf(client, CLINVAR)

    await client.post(f"/analysis/{vcf_id}/annotate")
    second = await client.post(f"/analysis/{vcf_id}/annotate")

    assert second.json()["annotations"] == 4
    assert await session.scalar(select(func.count(Annotation.id))) == 4


async def test_annotate_applies_every_annotation_file_of_the_project(client: AsyncClient):
    vcf_id = await setup_vcf(client, CLINVAR, CLINVAR)

    response = await client.post(f"/analysis/{vcf_id}/annotate")

    data = response.json()
    assert data["annotation_files"] == 2
    assert data["annotations"] == 8
    assert data["annotated_variants"] == 4


async def test_annotate_without_annotation_files(client: AsyncClient):
    vcf_id = await setup_vcf(client)

    response = await client.post(f"/analysis/{vcf_id}/annotate")

    assert response.status_code == 200
    assert response.json()["annotations"] == 0


async def test_annotate_unknown_vcf_file(client: AsyncClient):
    response = await client.post("/analysis/999/annotate")

    assert response.status_code == 404


async def test_annotate_unknown_assembly(client: AsyncClient):
    vcf_id = await setup_vcf(client, CLINVAR)

    response = await client.post(f"/analysis/{vcf_id}/annotate", params={"assembly": "hg19"})

    assert response.status_code == 422


async def test_missing_gene_and_significance_are_stored_as_null(
    client: AsyncClient, session: AsyncSession
):
    # ClinVar writes "-" for a missing gene and "na" for a missing significance.
    text = "\n".join(
        [
            "\t".join(SIMPLIFIED_COLUMNS),
            clinvar_row(1, "-", "na", "GRCh38", "1", 100, "A", "G"),
        ]
    )
    vcf_id = await setup_vcf(client, text)

    response = await client.post(f"/analysis/{vcf_id}/annotate")

    assert response.json()["annotations"] == 1  # the variant is matched, with empty values
    stored = await session.execute(select(Annotation.gene, Annotation.clinical_significance))
    assert stored.one() == (None, None)


# --- GET /analysis/{vcf_id}/variants --------------------------------------------------------


async def test_variants_without_filters_returns_all_with_annotations(client: AsyncClient):
    vcf_id = await annotated_vcf(client)

    response = await client.get(f"/analysis/{vcf_id}/variants")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 6
    assert data[0]["annotations"] == [
        {
            "annotation_file_id": data[0]["annotations"][0]["annotation_file_id"],
            "gene": "BRCA1",
            "clinical_significance": "Pathogenic",
        }
    ]
    assert data[3]["annotations"] == []  # chr2 G>C is not in ClinVar


@pytest.mark.parametrize(
    ("params", "expected_positions"),
    [
        ({"chrom": "chr1"}, [100, 200]),
        ({"gene": "BRCA1"}, [100, 200]),
        ({"significance": "Likely pathogenic"}, [200]),
        ({"significance": "Likely_pathogenic"}, [200]),
        ({"min_quality": 100}, [200, 300, 300]),
        ({"max_quality": 50}, [100, 400]),  # bounds are inclusive
        ({"min_af": 0.2, "max_af": 0.6}, [200, 300]),  # variants without AF never pass
        ({"gene": "BRCA1", "significance": "Benign"}, []),  # must hold on one annotation
        ({"limit": 2, "offset": 1}, [200, 300]),
    ],
)
async def test_variant_filters(client: AsyncClient, params, expected_positions):
    vcf_id = await annotated_vcf(client)

    response = await client.get(f"/analysis/{vcf_id}/variants", params=params)

    assert response.status_code == 200
    assert positions(response) == expected_positions


@pytest.mark.parametrize(
    "params",
    [
        {"min_quality": 100, "max_quality": 50},
        {"min_af": 0.6, "max_af": 0.2},
        {"min_af": 1.5},
        {"significance": "na"},
        {"limit": 0},
    ],
)
async def test_invalid_variant_filters(client: AsyncClient, params):
    vcf_id = await annotated_vcf(client)

    response = await client.get(f"/analysis/{vcf_id}/variants", params=params)

    assert response.status_code == 422


async def test_null_quality_matches_neither_quality_bound(client: AsyncClient):
    # A "." QUAL is stored as NULL. A NULL never satisfies a comparison, so the variant
    # is left out by a minimum and by a maximum alike, but it is still listed without filters.
    vcf = "\n".join(
        [
            "##fileformat=VCFv4.2",
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO",
            "chr1\t100\t.\tA\tG\t.\t.\t.",
            "chr1\t200\t.\tC\tT\t60\tPASS\t.",
        ]
    )
    vcf_id = await setup_vcf(client, CLINVAR, vcf=vcf)
    assert (await client.post(f"/analysis/{vcf_id}/annotate")).status_code == 200

    assert positions(await client.get(f"/analysis/{vcf_id}/variants")) == [100, 200]
    assert positions(
        await client.get(f"/analysis/{vcf_id}/variants", params={"min_quality": 0})
    ) == [200]
    assert positions(
        await client.get(f"/analysis/{vcf_id}/variants", params={"max_quality": 1000})
    ) == [200]


async def test_variants_unknown_vcf_file(client: AsyncClient):
    response = await client.get("/analysis/999/variants")

    assert response.status_code == 404


# --- GET /analysis/{vcf_id}/summary ---------------------------------------------------------


async def test_summary(client: AsyncClient):
    vcf_id = await annotated_vcf(client)

    response = await client.get(f"/analysis/{vcf_id}/summary")

    assert response.status_code == 200
    data = response.json()
    assert data["total_variants"] == 6
    quality = data["quality"]
    assert quality["count"] == 6
    assert quality["mean"] == pytest.approx(709 / 6)
    assert quality["median"] == pytest.approx(124.5)  # (99 + 150) / 2
    assert (quality["min"], quality["max"]) == (10, 200)

    buckets = data["allele_frequency"]["buckets"]
    assert len(buckets) == 10
    assert [b["count"] for b in buckets] == [1, 0, 1, 0, 0, 1, 0, 0, 0, 1]  # 1.0 in the last
    assert buckets[2] == {"lower": 0.2, "upper": 0.3, "count": 1}
    assert data["allele_frequency"]["missing"] == 2

    assert data["top_genes"] == [
        {"gene": "BRCA1", "variant_count": 2},
        {"gene": "MT-ND1", "variant_count": 1},
        {"gene": "TP53", "variant_count": 1},
    ]
    assert [s["clinical_significance"] for s in data["clinical_significance"]] == [
        "Benign",
        "Likely_pathogenic",
        "Pathogenic",
        "Uncertain_significance",
    ]


async def test_summary_before_annotation(client: AsyncClient):
    vcf_id = await setup_vcf(client, CLINVAR)

    data = (await client.get(f"/analysis/{vcf_id}/summary")).json()

    assert data["top_genes"] == []
    assert data["clinical_significance"] == []


async def test_summary_unknown_vcf_file(client: AsyncClient):
    response = await client.get("/analysis/999/summary")

    assert response.status_code == 404


# --- GET /analysis/{vcf_id}/high-risk-variants ----------------------------------------------


async def test_high_risk_with_default_thresholds(client: AsyncClient):
    vcf_id = await annotated_vcf(client)

    response = await client.get(f"/analysis/{vcf_id}/high-risk-variants")

    assert response.status_code == 200
    # pos 100 is Pathogenic but QUAL 50 < 100; pos 200 is Likely_pathogenic, QUAL 150, AF 0.5
    assert positions(response) == [200]


async def test_high_risk_with_lower_thresholds(client: AsyncClient):
    vcf_id = await annotated_vcf(client)

    response = await client.get(
        f"/analysis/{vcf_id}/high-risk-variants", params={"min_qual": 0, "min_af": 0}
    )

    assert positions(response) == [100, 200]  # Benign and Uncertain are never high-risk


async def test_high_risk_leaves_out_the_combined_pathogenic_likely_pathogenic(client: AsyncClient):
    # Only Pathogenic and Likely_pathogenic count as high-risk; the combined value does not.
    combined = "\n".join(
        [
            "\t".join(SIMPLIFIED_COLUMNS),
            clinvar_row(1, "BRCA1", "Pathogenic/Likely pathogenic", "GRCh38", "1", 200, "C", "T"),
        ]
    )
    vcf_id = await setup_vcf(client, combined)
    assert (await client.post(f"/analysis/{vcf_id}/annotate")).status_code == 200

    high_risk = await client.get(
        f"/analysis/{vcf_id}/high-risk-variants", params={"min_qual": 0, "min_af": 0}
    )
    assert high_risk.status_code == 200
    assert positions(high_risk) == []

    # The variant is still annotated; the filter endpoint finds it by the stored value.
    filtered = await client.get(
        f"/analysis/{vcf_id}/variants", params={"significance": "Pathogenic/Likely_pathogenic"}
    )
    assert positions(filtered) == [200]


async def test_high_risk_invalid_threshold(client: AsyncClient):
    vcf_id = await annotated_vcf(client)

    response = await client.get(f"/analysis/{vcf_id}/high-risk-variants", params={"min_af": 2})

    assert response.status_code == 422


async def test_high_risk_unknown_vcf_file(client: AsyncClient):
    response = await client.get("/analysis/999/high-risk-variants")

    assert response.status_code == 404


# --- cascades -------------------------------------------------------------------------------


async def test_deleting_the_vcf_file_removes_its_annotations(
    client: AsyncClient, session: AsyncSession
):
    vcf_id = await annotated_vcf(client)
    project_id = (await client.get("/projects/")).json()[0]["id"]

    await client.delete(f"/projects/{project_id}/vcf/{vcf_id}")

    assert await session.scalar(select(func.count(Annotation.id))) == 0


async def test_deleting_an_annotation_file_removes_its_annotations(client: AsyncClient):
    vcf_id = await annotated_vcf(client)
    project_id = (await client.get("/projects/")).json()[0]["id"]
    annotation_id = (await client.get(f"/projects/{project_id}/annotation/")).json()[0]["id"]

    await client.delete(f"/projects/{project_id}/annotation/{annotation_id}")

    response = await client.get(f"/analysis/{vcf_id}/variants", params={"gene": "BRCA1"})
    assert response.json() == []

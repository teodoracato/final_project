import pytest

from app.parsers.vcf_parser import VcfParseError, parse_vcf

FILE_FORMAT = "##fileformat=VCFv4.2"
CHROM_LINE = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"


def read_variants(*lines: str) -> list[dict]:
    """Parse the lines as a whole file and return every variant row."""
    _, variants = parse_vcf(list(lines))
    return list(variants)


def test_returns_file_format_from_header():
    file_format, _ = parse_vcf([FILE_FORMAT, CHROM_LINE])

    assert file_format == "VCFv4.2"


def test_multi_allelic_line_gives_one_row_per_alt_with_its_own_af():
    rows = read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t5\trs9\tA\tG,T\t30\tPASS\tAF=0.1,0.2;DP=4")

    assert [(row["alt"], row["af"]) for row in rows] == [("G", 0.1), ("T", 0.2)]
    assert all(row["chrom"] == "chr1" and row["pos"] == 5 for row in rows)
    assert all(row["variant_id"] == "rs9" and row["qual"] == 30.0 for row in rows)


def test_alt_dot_is_stored_as_none():
    rows = read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t5\t.\tA\t.\t.\t.\t.")

    assert len(rows) == 1
    assert rows[0]["alt"] is None
    assert rows[0]["variant_id"] is None
    assert rows[0]["qual"] is None
    assert rows[0]["filter"] is None
    assert rows[0]["af"] is None


def test_dot_inside_an_alt_list_is_stored_as_none_with_its_af():
    rows = read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t5\trs1\tA\tG,.\t.\t.\tAF=0.1,.")

    assert [(row["alt"], row["af"]) for row in rows] == [("G", 0.1), (None, None)]


def test_line_without_af_has_none_af():
    rows = read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t5\trs1\tA\tG\t.\tPASS\tDP=3")

    assert rows[0]["af"] is None


def test_flag_only_info_is_accepted():
    rows = read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t5\trs1\tA\tG\t.\tPASS\tDB;H2")

    assert rows[0]["alt"] == "G"


def test_blank_lines_are_skipped():
    rows = read_variants(FILE_FORMAT, "", CHROM_LINE, "", "chr1\t5\trs1\tA\tG\t.\t.\t.", "")

    assert len(rows) == 1


def test_af_count_mismatch_names_the_line():
    with pytest.raises(VcfParseError, match="Line 3: AF has 1 value"):
        read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t1\t.\tA\tG,T\t.\t.\tAF=0.5")


def test_invalid_position_names_the_line():
    with pytest.raises(VcfParseError, match="Line 3: invalid position 'x'"):
        read_variants(FILE_FORMAT, CHROM_LINE, "chr1\tx\t.\tA\tG\t.\t.\t.")


def test_invalid_quality_names_the_line():
    with pytest.raises(VcfParseError, match="Line 3: invalid number 'high'"):
        read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t1\t.\tA\tG\thigh\t.\t.")


def test_short_data_line_is_rejected():
    with pytest.raises(VcfParseError, match="at least 8 columns"):
        read_variants(FILE_FORMAT, CHROM_LINE, "chr1\t1\t.\tA\tG")


def test_data_before_header_is_rejected():
    with pytest.raises(VcfParseError, match="Line 1: data found before #CHROM header"):
        parse_vcf(["chr1\t1\t.\tA\tG\t.\t.\t."])


def test_missing_header_is_rejected():
    with pytest.raises(VcfParseError, match="Missing #CHROM header line"):
        parse_vcf([FILE_FORMAT])


def test_missing_file_format_is_rejected():
    with pytest.raises(VcfParseError, match="Missing or invalid ##fileformat"):
        parse_vcf([CHROM_LINE])


def test_wrong_file_format_is_rejected():
    with pytest.raises(VcfParseError, match="Missing or invalid ##fileformat"):
        parse_vcf(["##fileformat=BED", CHROM_LINE])


def test_wrong_column_names_are_rejected():
    with pytest.raises(VcfParseError, match="Line 2: invalid header line"):
        parse_vcf([FILE_FORMAT, "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO_X"])


def test_header_errors_are_raised_before_any_data_is_read():
    # The header is checked when parse_vcf is called, not when the rows are consumed.
    with pytest.raises(VcfParseError):
        parse_vcf([FILE_FORMAT, "#CHROM\tbad"])


def test_data_errors_are_raised_while_the_rows_are_consumed():
    _, variants = parse_vcf([FILE_FORMAT, CHROM_LINE, "chr1\tx\t.\tA\tG\t.\t.\t."])

    with pytest.raises(VcfParseError, match="invalid position"):
        list(variants)

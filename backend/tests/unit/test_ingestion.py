from conftest import POINT_PAPER, write_paper

from devinah.ingestion.names import first_author, parse_filename
from devinah.ingestion.pdf import parse_pdf


def test_parse_preserves_structure_and_pages(tmp_path):
    path = write_paper(tmp_path, "Lang_Alex_2019_Pillar_Encoders.pdf", POINT_PAPER)
    document = parse_pdf(path)

    assert document["title"] == POINT_PAPER["title"]
    assert document["title_source"] == "pdf"
    assert document["first_author"] == "Lang, Alex"
    assert document["year"] == 2019
    assert document["abstract"]["page"] == 1
    assert document["abstract"]["text"].startswith("Object detection in lidar")
    titles = [section["title"] for section in document["sections"]]
    assert titles[:5] == ["Abstract", "1 Introduction", "2 Method", "3 Experiments", "4 Conclusion"]
    assert titles[-1] == "References"
    assert len(document["references"]) == 2
    assert document["references"][1].startswith("[2] Y. Zhou")
    # References are kept out of retrievable chunks; every chunk has a page and section.
    assert all("VoxelNet: End-to-end" not in chunk["text"] for chunk in document["chunks"])
    assert all(chunk["page"] >= 1 and chunk["section"] for chunk in document["chunks"])
    experiments = [c for c in document["chunks"] if c["section"] == "3 Experiments"]
    assert "learning rate of 0.0002" in experiments[0]["text"]
    assert document["keyphrases"]


def test_filename_convention_and_byline_order():
    assert parse_filename("Li_Jiachen_2020_EvolveGraph") == (
        "Li Jiachen",
        2020,
        "EvolveGraph",
        True,
    )
    assert parse_filename("GNSS&#x3a;IMU notes")[2] == "GNSS:IMU notes"
    # The byline decides which filename token is the surname.
    assert first_author("Li Jiachen", "Jiachen Li1,2 Fan Yang2", True)[0] == "Li, Jiachen"
    assert first_author("Hai Wang", "Hai Wang * , Junhao Liu", True)[0] == "Wang, Hai"
    # Without a byline: initials mark the surname; underscores mean Surname_Given.
    assert first_author("R. E. KALMAN", "", False)[0] == "Kalman, R. E."
    assert first_author("Shan Tixiao", "", True)[0] == "Shan, Tixiao"
    assert first_author("Andreas Geiger", "", False)[0] == "Geiger, Andreas"
    assert first_author("Soltanirad, Mohammad", "", False)[0] == "Soltanirad, Mohammad"


def test_multi_line_title_survives_abbreviated_filename_and_close_byline(tmp_path):
    import pymupdf

    path = tmp_path / "Pandey_Gaurav_2012_Extrinsic_Cali_Lidar.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 60), "Journal of Field Robotics", fontsize=18, fontname="hebo")
    page.insert_text(
        (72, 100),
        "Automatic Extrinsic Calibration of Vision and Lidar by",
        fontsize=17,
        fontname="hebo",
    )
    page.insert_text((72, 124), "Maximizing Mutual Information", fontsize=17, fontname="hebo")
    page.insert_text((72, 150), "Gaurav Pandey, James McBride", fontsize=16.6, fontname="helv")
    page.insert_text((72, 190), "Abstract", fontsize=10, fontname="hebo")
    page.insert_text(
        (72, 206), "This paper reports an algorithm for extrinsic calibration.", fontsize=10
    )
    document.save(path)
    parsed = parse_pdf(path)
    # The banner shares no word with the filename and is skipped; the second title line
    # is kept even though the abbreviated filename does not mention it; the regular-weight
    # byline is not merged into the bold title.
    assert parsed["title"] == (
        "Automatic Extrinsic Calibration of Vision and Lidar by Maximizing Mutual Information"
    )
    assert parsed["first_author"] == "Pandey, Gaurav"

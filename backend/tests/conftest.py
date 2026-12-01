from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from devinah.core.config import Settings
from devinah.core.security import hash_password
from devinah.main import create_app


def make_pdf(
    path: Path,
    title: str,
    byline: str,
    abstract: str,
    sections: list[tuple[str, str]],
    references: list[str] | None = None,
) -> Path:
    """Write a small two-page paper with real font-size structure."""
    document = pymupdf.open()
    page = document.new_page()
    y = 72

    def write(text: str, size: float, bold: bool = False, width: int = 470) -> None:
        nonlocal page, y
        font = "hebo" if bold else "helv"
        lines = []
        current = ""
        for word in text.split():
            candidate = f"{current} {word}".strip()
            if pymupdf.get_text_length(candidate, fontname=font, fontsize=size) > width:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
        if y + len(lines) * size * 1.4 > 760:
            page = document.new_page()
            y = 72
        for line in lines:
            page.insert_text((72, y), line, fontsize=size, fontname=font)
            y += size * 1.4
        y += size * 0.8

    write(title, 18, bold=True)
    write(byline, 11)
    write("Abstract", 10, bold=True)
    write(abstract, 10)
    for heading, body in sections:
        write(heading, 12, bold=True)
        write(body, 10)
    if references:
        write("References", 12, bold=True)
        for number, reference in enumerate(references, 1):
            write(f"[{number}] {reference}", 9)
    document.save(path)
    document.close()
    return path


POINT_PAPER = {
    "title": "Pillar Encoders for Fast Lidar Object Detection",
    "byline": "Alex Lang, Sourabh Vora, Holger Caesar",
    "abstract": (
        "Object detection in lidar point clouds is important for autonomous driving. We propose "
        "a pillar encoder that organizes points in vertical columns and runs at 62 Hz. "
        "Experiments on the KITTI benchmark show strong accuracy."
    ),
    "sections": [
        (
            "1 Introduction",
            "Detection from lidar is a key problem for self-driving cars. A pillar is "
            "a vertical column of points in the Bird's Eye View (BEV) grid. Our encoder learns "
            "features of each pillar with a small PointNet. Previous voxel methods are slow.",
        ),
        (
            "2 Method",
            "The network consists of three stages: a pillar feature encoder, a 2D "
            "convolutional backbone, and an SSD detection head. "
            "The backbone uses ResNet-18 blocks.",
        ),
        (
            "3 Experiments",
            "We evaluate on the KITTI dataset using the official validation split with "
            "3712 training samples and 3769 validation samples. We train with the Adam optimizer "
            "with a learning rate of 0.0002 and a batch size of 2 for 160 epochs. Training used "
            "one NVIDIA V100 GPU and PyTorch. We report mAP at an IoU threshold of 0.7.",
        ),
        (
            "4 Conclusion",
            "Pillar encoders give fast and accurate lidar detection. A limitation is "
            "lower accuracy on small pedestrians at long range.",
        ),
    ],
    "references": [
        "C. Qi et al. PointNet: Deep learning on point sets for 3D classification. In CVPR, 2017.",
        "Y. Zhou and O. Tuzel. VoxelNet: End-to-end learning for point cloud based 3D object "
        "detection. In CVPR, 2018.",
    ],
}

TRAJECTORY_PAPER = {
    "title": "Social Pooling Networks for Pedestrian Trajectory Prediction",
    "byline": "Alexandre Alahi, Kratarth Goel",
    "abstract": (
        "Pedestrians follow social conventions when walking in crowds. We predict future "
        "trajectories with an LSTM that shares hidden states through social pooling."
    ),
    "sections": [
        (
            "1 Introduction",
            "Trajectory prediction for pedestrians requires modelling interactions "
            "between people walking in crowded spaces.",
        ),
        (
            "2 Method",
            "Each person is modelled by a Long Short-Term Memory (LSTM) network. A social "
            "pooling layer shares hidden states between neighbours.",
        ),
        (
            "3 Experiments",
            "We evaluate on the ETH and UCY datasets with average displacement error "
            "and final displacement error. We use RMSprop with a learning rate of 0.003.",
        ),
    ],
    "references": [],
}


def write_paper(directory: Path, filename: str, paper: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    return make_pdf(
        directory / filename,
        paper["title"],
        paper["byline"],
        paper["abstract"],
        paper["sections"],
        paper.get("references"),
    )


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        library_dir=tmp_path / "library",
        library_owner="reader",
        state_dir=tmp_path / "state",
        index_on_startup=False,
        index_workers=1,
    )


@pytest.fixture
def library(settings) -> Path:
    write_paper(settings.library_dir, "Lang_Alex_2019_Pillar_Encoders.pdf", POINT_PAPER)
    write_paper(settings.library_dir, "Alahi_Alexandre_2016_Social_Pooling.pdf", TRAJECTORY_PAPER)
    return settings.library_dir


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        add_user(test_client, "reader", "correct horse")
        response = test_client.post(
            "/api/auth/login", json={"username": "reader", "password": "correct horse"}
        )
        assert response.status_code == 200
        yield test_client


def add_user(client: TestClient, username: str, password: str = "analytical") -> None:
    with client.app.state.store.transaction() as conn:
        conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, hash_password(password)),
        )

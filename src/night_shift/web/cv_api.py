"""API do editor de CV: lê o YAML de um tipo de vaga, mostra a prévia e grava texto e PDF."""

import base64
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from night_shift.adapters.cv_file import cv_version, save_cv
from night_shift.adapters.render.cv_pdf import (
    RenderInfo,
    page_count,
    page_png,
    render_cv_pdf_info,
)
from night_shift.config import ConfigError, CVMaster, load_cv, load_profile
from night_shift.domain.cv import clean_cv, default_cv, language_gaps
from night_shift.domain.naming import stable_cv_name
from night_shift.web.api import from_app

Stack = Literal["python", "ia", "java"]
Lang = Literal["pt", "en"]


class CvDoc(BaseModel):
    cv: CVMaster
    version: str
    name: str  # nome e e-mail do topo do CV vêm do profile.yaml
    email: str
    has_other: bool  # existe a versão no outro idioma
    gaps: list[str]


class Preview(BaseModel):
    image: str  # a primeira página, PNG em base64
    pages: int
    scale: float
    dropped_courses: bool
    trimmed_bullets: int


class SaveIn(BaseModel):
    cv: CVMaster
    version: str


def build_cv_api(profile_file: Path, cv_dir: Path, source: Callable[[str, str], Path]) -> APIRouter:
    api = APIRouter(prefix="/api/cv", tags=["cv"])

    def file_of(stack: str, lang: str) -> Path:
        path = source(stack, lang)
        if not path.is_file():
            raise HTTPException(404, "esse CV não existe")
        return path

    def read[T](load: Callable[[Path], T], path: Path) -> T:
        try:
            return load(path)
        except ConfigError as e:
            raise HTTPException(500, f"o {path.name} tem um erro: {e}") from e

    def clean(cv: CVMaster) -> CVMaster:
        try:
            return clean_cv(cv)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    def render(cv: CVMaster, lang: str, out: Path) -> RenderInfo:
        prof = read(load_profile, profile_file)
        return render_cv_pdf_info(default_cv(cv), prof.name, prof.email, out, lang)

    def doc(stack: str, lang: str) -> CvDoc:
        path = file_of(stack, lang)
        cv, prof = read(load_cv, path), read(load_profile, profile_file)
        other = source(stack, "en" if lang == "pt" else "pt")
        gaps: list[str] = []
        if other.is_file():
            pair = (cv, read(load_cv, other))
            gaps = language_gaps(*(pair if lang == "pt" else pair[::-1]))
        return CvDoc(
            cv=cv,
            version=cv_version(path),
            name=prof.name,
            email=prof.email,
            has_other=other.is_file(),
            gaps=gaps,
        )

    @api.get("/{stack}/{lang}")
    def get(stack: Stack, lang: Lang) -> CvDoc:
        return doc(stack, lang)

    @api.post("/{stack}/{lang}/preview", dependencies=[Depends(from_app)])
    def preview(stack: Stack, lang: Lang, body: CVMaster) -> Preview:
        """O CV exatamente como sairia no PDF, sem gravar nada."""
        with tempfile.TemporaryDirectory() as tmp:
            info = render(clean(body), lang, Path(tmp) / "cv.pdf")
            return Preview(
                image=base64.b64encode(page_png(info.path)).decode(),
                pages=page_count(info.path),
                scale=info.scale,
                dropped_courses=info.dropped_courses,
                trimmed_bullets=info.trimmed_bullets,
            )

    @api.post("/{stack}/{lang}", dependencies=[Depends(from_app)])
    def save(stack: Stack, lang: Lang, body: SaveIn) -> CvDoc:
        """Texto e PDF mudam juntos: se um dos dois falhar, o outro fica como estava."""
        path = file_of(stack, lang)
        if cv_version(path) != body.version:
            raise HTTPException(
                409, "o arquivo deste CV mudou fora desta tela; descarte as mudanças e refaça"
            )
        cv = clean(body.cv)
        cv_dir.mkdir(parents=True, exist_ok=True)
        person = read(load_profile, profile_file).short_name
        pdf = cv_dir / stable_cv_name(cv_dir, person, stack, lang)
        before = pdf.read_bytes() if pdf.exists() else None
        draft = pdf.with_suffix(".tmp")
        try:
            render(cv, lang, draft)
            try:
                os.replace(draft, pdf)
            except PermissionError as e:
                raise HTTPException(
                    409, f"o {pdf.name} está aberto em outro programa; feche e salve de novo"
                ) from e
            try:
                save_cv(path, cv)
            except Exception as e:
                if before is None:
                    pdf.unlink(missing_ok=True)
                else:
                    pdf.write_bytes(before)
                raise HTTPException(500, f"não salvei: {e}") from e
        finally:
            draft.unlink(missing_ok=True)
        return doc(stack, lang)

    return api

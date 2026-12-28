from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import ensure_utc, get_db, utc_now
from app.integrations.glean_archiver import archive_markdown_to_glean
from app.models import ContentSkill, GeneratedPost
from app.pipeline.content_skills import (
    BUILTIN_CONTENT_SKILLS,
    export_skill_to_markdown,
    parse_skill_markdown,
    seed_builtin_content_skills,
)
from app.pipeline.content_studio import default_editor, generate_post_with_skill
from app.schemas import (
    ContentSkillCreate,
    ContentSkillOut,
    ContentSkillUpdate,
    GeneratedPostOut,
    GeneratedPostUpdate,
    GeneratePostRequest,
    PolishPostRequest,
    SkillImportMarkdownRequest,
)

router = APIRouter(prefix="/api/studio", tags=["studio"])


def _ensure_seeded(db: Session) -> None:
    if db.scalar(select(ContentSkill.id).limit(1)) is None:
        seed_builtin_content_skills(db)


def _unique_slug(db: Session, base: str) -> str:
    clean = re.sub(r"[^a-z0-9\-]+", "-", (base or "custom-skill").lower()).strip("-")[:80] or "custom-skill"
    if db.scalar(select(ContentSkill.id).where(ContentSkill.slug == clean)) is None:
        return clean
    return f"{clean}-{uuid.uuid4().hex[:6]}"


@router.get("/public-skills", response_model=list[ContentSkillOut])
def list_public_skills(db: Session = Depends(get_db)):
    # Built-ins can be edited privately. Only their identity and availability come from the database.
    rows = db.execute(
        select(ContentSkill.id, ContentSkill.slug, ContentSkill.created_at)
        .where(ContentSkill.is_builtin.is_(True), ContentSkill.enabled.is_(True))
    )
    enabled = {row.slug: row for row in rows}
    public = [
        ContentSkill(id=row.id, created_at=row.created_at, updated_at=row.created_at, usage_count=0, **spec)
        for spec in BUILTIN_CONTENT_SKILLS
        if (row := enabled.get(spec["slug"])) is not None
    ]
    for skill in public:
        skill.editorial_guide = default_editor(skill)
    return public


@router.post("/preview", response_model=GeneratedPostOut)
async def preview_studio_post(payload: GeneratePostRequest, db: Session = Depends(get_db)):
    if payload.require_ai or payload.auto_select:
        raise HTTPException(status_code=400, detail="公开预览只整理原文，请在工坊配置个人 AI 后写稿。")
    skill = next((s for s in list_public_skills(db) if payload.skill_id in (s.id, s.slug)), None)
    if skill is None:
        raise HTTPException(status_code=404, detail="所选公开模板不存在")
    if len(payload.event_ids) > 40:
        raise HTTPException(status_code=400, detail="单次预览最多选择 40 条事件")
    try:
        return await generate_post_with_skill(
            db,
            skill=skill,
            event_ids=payload.event_ids,
            custom_topic=payload.custom_topic,
            extra_instruction=payload.extra_instruction,
            selected_facts=payload.selected_facts,
            selected_fact_event_ids=payload.selected_fact_event_ids,
            material_urls=payload.material_urls,
            selected_quotes=payload.selected_quotes,
            my_reflection=payload.my_reflection,
            preview=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/skills", response_model=list[ContentSkillOut])
def list_content_skills(
    platform: str | None = Query(default=None),
    enabled_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    _ensure_seeded(db)
    stmt = select(ContentSkill)
    if platform:
        stmt = stmt.where(ContentSkill.platform == platform)
    if enabled_only:
        stmt = stmt.where(ContentSkill.enabled.is_(True))
    rows = db.scalars(stmt.order_by(ContentSkill.is_builtin.desc(), ContentSkill.usage_count.desc(), ContentSkill.created_at.asc())).all()
    # Old installations have blank sample fields. Supply catalog previews without
    # persisting anything over an administrator's saved writing preferences.
    examples = {spec["slug"]: spec["example_output"] for spec in BUILTIN_CONTENT_SKILLS}
    rows_by_id = {row.id: row for row in rows}
    results = [ContentSkillOut.model_validate(row) for row in rows]
    for skill in results:
        if skill.is_builtin and not skill.example_output:
            skill.example_output = examples.get(skill.slug, "")
        raw_row = rows_by_id.get(skill.id)
        if raw_row is not None:
            skill.editorial_guide = default_editor(raw_row)
    return results


@router.post("/skills", response_model=ContentSkillOut, status_code=201)
def create_content_skill(payload: ContentSkillCreate, db: Session = Depends(get_db)):
    _ensure_seeded(db)
    slug = _unique_slug(db, payload.slug or payload.name)
    skill = ContentSkill(
        slug=slug,
        name=payload.name.strip(),
        description=payload.description.strip(),
        platform=payload.platform,
        tone=payload.tone.strip() or "克制专业",
        target_audience=payload.target_audience.strip() or "AI 从业者",
        system_prompt=payload.system_prompt.strip(),
        output_structure=payload.output_structure.strip(),
        rules_json=dict(payload.rules_json or {}),
        example_output=payload.example_output.strip(),
        is_builtin=False,
        enabled=payload.enabled,
    )
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return ContentSkillOut.model_validate(skill)


@router.put("/skills/{skill_id}", response_model=ContentSkillOut)
def update_content_skill(skill_id: str, payload: ContentSkillUpdate, db: Session = Depends(get_db)):
    skill = db.scalar(select(ContentSkill).where(or_(ContentSkill.id == skill_id, ContentSkill.slug == skill_id)))
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill 不存在")

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(skill, field, value)
    skill.updated_at = utc_now()
    db.commit()
    db.refresh(skill)
    return ContentSkillOut.model_validate(skill)


@router.delete("/skills/{skill_id}")
def delete_content_skill(skill_id: str, db: Session = Depends(get_db)):
    skill = db.scalar(select(ContentSkill).where(or_(ContentSkill.id == skill_id, ContentSkill.slug == skill_id)))
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    if skill.is_builtin:
        raise HTTPException(status_code=400, detail="内置 Skill 不可删除，可选择停用或重置为默认配置")
    db.delete(skill)
    db.commit()
    return {"ok": True}


@router.post("/skills/{skill_id}/reset", response_model=ContentSkillOut)
def reset_builtin_skill(skill_id: str, db: Session = Depends(get_db)):
    skill = db.scalar(select(ContentSkill).where(or_(ContentSkill.id == skill_id, ContentSkill.slug == skill_id)))
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    spec = next((s for s in BUILTIN_CONTENT_SKILLS if s["slug"] == skill.slug), None)
    if spec is None:
        raise HTTPException(status_code=400, detail="该 Skill 非内置模板，无法重置")
    for k in ("name", "description", "platform", "tone", "target_audience", "system_prompt", "output_structure", "rules_json", "example_output", "enabled"):
        setattr(skill, k, spec[k])
    skill.updated_at = utc_now()
    db.commit()
    db.refresh(skill)
    return ContentSkillOut.model_validate(skill)


@router.post("/skills/import-md", response_model=ContentSkillOut, status_code=201)
def import_skill_markdown(payload: SkillImportMarkdownRequest, db: Session = Depends(get_db)):
    _ensure_seeded(db)
    parsed = parse_skill_markdown(payload.markdown, references=payload.references)
    parsed["slug"] = _unique_slug(db, parsed["slug"])
    skill = ContentSkill(**parsed)
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return ContentSkillOut.model_validate(skill)


@router.get("/skills/{skill_id}/export-md")
def export_skill_markdown(skill_id: str, db: Session = Depends(get_db)):
    skill = db.scalar(select(ContentSkill).where(or_(ContentSkill.id == skill_id, ContentSkill.slug == skill_id)))
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    return {
        "slug": skill.slug,
        "filename": f"{skill.slug}.SKILL.md",
        "markdown": export_skill_to_markdown(skill),
    }


def _enabled_skill(db: Session, skill_id: str) -> ContentSkill:
    _ensure_seeded(db)
    skill = db.scalar(
        select(ContentSkill).where(or_(ContentSkill.id == skill_id, ContentSkill.slug == skill_id))
    )
    if skill is None:
        raise HTTPException(status_code=404, detail="所选 Skill 不存在")
    if not skill.enabled:
        raise HTTPException(status_code=400, detail="该 Skill 当前处于停用状态，请先在 Skills 配置中心启用")
    return skill


@router.post("/posts", response_model=GeneratedPostOut, status_code=201)
def create_blank_post(
    skill_id: str = Body(embed=True, min_length=1, max_length=120), db: Session = Depends(get_db)
):
    skill = _enabled_skill(db, skill_id)
    post = GeneratedPost(
        skill_id=skill.id, skill_name=skill.name, platform=skill.platform,
        title="", content_md="", metadata_json={"handwritten": True, "word_count": 0},
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return GeneratedPostOut.model_validate(post)


@router.post("/generate", response_model=GeneratedPostOut)
async def generate_studio_post(payload: GeneratePostRequest, db: Session = Depends(get_db)):
    skill = _enabled_skill(db, payload.skill_id)
    try:
        post = await generate_post_with_skill(
            db,
            skill=skill,
            event_ids=payload.event_ids,
            custom_topic=payload.custom_topic,
            extra_instruction=payload.extra_instruction,
            selected_facts=payload.selected_facts,
            selected_fact_event_ids=payload.selected_fact_event_ids,
            material_urls=payload.material_urls,
            selected_quotes=payload.selected_quotes,
            my_reflection=payload.my_reflection,
            template_only=payload.template_only,
            require_ai=payload.require_ai,
            auto_select=payload.auto_select,
            writing_style=payload.writing_style,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return GeneratedPostOut.model_validate(post)


@router.post("/posts/{post_id}/polish", response_model=GeneratedPostOut, status_code=201)
async def polish_studio_post(post_id: str, payload: PolishPostRequest, db: Session = Depends(get_db)):
    original = db.get(GeneratedPost, post_id)
    if original is None:
        raise HTTPException(status_code=404, detail="稿件不存在")
    if ensure_utc(original.updated_at) != ensure_utc(payload.updated_at):
        raise HTTPException(status_code=409, detail="原稿已在其他页面更新，请刷新后再润色。")
    skill = _enabled_skill(db, payload.skill_id)
    selection = payload.selection
    if selection is not None:
        if skill.platform != original.platform:
            raise HTTPException(status_code=400, detail="局部改写时请使用原平台。")
        if not original.content_md.startswith(selection.text, selection.start):
            raise HTTPException(status_code=409, detail="选中文字与已保存的原稿不一致，请重新选择。")
    if (skill.platform != original.platform and not payload.adapt_platform) or not original.content_md.strip():
        raise HTTPException(status_code=400, detail="请填写正文，选择与原稿平台相同的技能。")
    try:
        post = await generate_post_with_skill(
            db, skill=skill, event_ids=[], polish_source=original,
            extra_instruction=payload.extra_instruction,
            writing_style=payload.writing_style,
            selection=(selection.start, selection.text) if selection is not None else None,
            selected_facts=payload.selected_facts, selected_quotes=payload.selected_quotes,
            my_reflection=payload.my_reflection,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return GeneratedPostOut.model_validate(post)


@router.get("/posts", response_model=list[GeneratedPostOut])
def list_generated_posts(
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(GeneratedPost)
    if platform:
        stmt = stmt.where(GeneratedPost.platform == platform)
    if status:
        stmt = stmt.where(GeneratedPost.status == status)
    rows = db.scalars(stmt.order_by(GeneratedPost.updated_at.desc(), GeneratedPost.created_at.desc()).limit(limit)).all()
    return [GeneratedPostOut.model_validate(r) for r in rows]


@router.patch("/posts/{post_id}", response_model=GeneratedPostOut)
def update_generated_post(post_id: str, payload: GeneratedPostUpdate, db: Session = Depends(get_db)):
    post = db.get(GeneratedPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="稿件不存在")
    if payload.title is not None:
        post.title = payload.title.strip()
    if payload.content_md is not None:
        meta = dict(post.metadata_json or {})
        if payload.content_md != post.content_md and meta.get("ai_enhanced"):
            meta.pop("summary", None)
        post.content_md = payload.content_md
        meta["word_count"] = len(payload.content_md)
        post.metadata_json = meta
    if payload.status is not None:
        post.status = payload.status
    post.updated_at = utc_now()
    db.commit()
    db.refresh(post)
    return GeneratedPostOut.model_validate(post)


@router.delete("/posts/{post_id}")
def delete_generated_post(post_id: str, db: Session = Depends(get_db)):
    post = db.get(GeneratedPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="稿件不存在")
    db.delete(post)
    db.commit()
    return {"ok": True}


@router.post("/posts/{post_id}/archive-glean")
async def archive_post_to_glean(post_id: str, db: Session = Depends(get_db)):
    post = db.get(GeneratedPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="稿件不存在")
    try:
        arc = await archive_markdown_to_glean(
            db,
            target_type="post",
            target_key=post.id,
            title=f"[AI HOT 稿件 · {post.skill_name}] {post.title}",
            markdown_content=post.content_md,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    post.status = "archived"
    db.commit()
    return {
        "ok": True,
        "archive": {
            "document_id": arc.document_id,
            "action": arc.action,
            "status": arc.status,
        },
    }

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.services.rules import (
    DuplicatePhrase,
    EmojiNotAllowed,
    PhraseNotSingleWord,
    RuleService,
)

CHAT = -1001234567890


@pytest.fixture
async def servicio(session_factory: async_sessionmaker[AsyncSession]) -> RuleService:
    service = RuleService(session_factory)
    await service.ensure_group(CHAT, "Los del chupito")
    return service


async def test_un_grupo_sin_reglas_da_un_indice_vacio(servicio: RuleService) -> None:
    config = await servicio.refresh(CHAT)
    assert config is not None
    assert not config.index


async def test_anadir_una_regla_la_deja_en_el_indice(servicio: RuleService) -> None:
    await servicio.add_rule(CHAT, "Cerveza", "🍾")
    config = servicio.get(CHAT)
    assert config is not None
    coincidencias = config.index.match(["quiero", "cerveza"])
    assert [r.emoji for r in coincidencias] == ["🍾"]


async def test_la_palabra_se_guarda_normalizada_y_tal_cual_la_escribio_el_admin(
    servicio: RuleService,
) -> None:
    regla = await servicio.add_rule(CHAT, "  ¡CERVEZA!  ", "🍾")
    assert regla.phrase == "¡CERVEZA!"
    assert regla.phrase_norm == "cerveza"


async def test_rechaza_una_frase_de_varias_palabras(servicio: RuleService) -> None:
    with pytest.raises(PhraseNotSingleWord):
        await servicio.add_rule(CHAT, "me voy a la cama", "🍾")


async def test_rechaza_una_frase_vacia(servicio: RuleService) -> None:
    with pytest.raises(PhraseNotSingleWord):
        await servicio.add_rule(CHAT, "   !!!   ", "🍾")


async def test_rechaza_una_palabra_demasiado_larga(servicio: RuleService) -> None:
    with pytest.raises(PhraseNotSingleWord):
        await servicio.add_rule(CHAT, "a" * 65, "🍾")


async def test_rechaza_un_emoji_no_permitido(servicio: RuleService) -> None:
    with pytest.raises(EmojiNotAllowed):
        await servicio.add_rule(CHAT, "cerveza", "🥃")


async def test_rechaza_la_misma_palabra_dos_veces_aunque_cambie_el_formato(
    servicio: RuleService,
) -> None:
    await servicio.add_rule(CHAT, "cerveza", "🍾")
    with pytest.raises(DuplicatePhrase):
        await servicio.add_rule(CHAT, "CERVEZÀ", "🥴")


async def test_las_reglas_nuevas_van_al_final(servicio: RuleService) -> None:
    a = await servicio.add_rule(CHAT, "cerveza", "🍾")
    b = await servicio.add_rule(CHAT, "chupito", "🥴")
    assert (a.position, b.position) == (0, 1)


async def test_move_rule_intercambia_posiciones(servicio: RuleService) -> None:
    a = await servicio.add_rule(CHAT, "cerveza", "🍾")
    b = await servicio.add_rule(CHAT, "chupito", "🥴")
    await servicio.move_rule(b.id, -1)
    reglas = await servicio.list_rules(CHAT)
    assert [r.id for r in reglas] == [b.id, a.id]


async def test_move_rule_en_el_extremo_no_hace_nada(servicio: RuleService) -> None:
    a = await servicio.add_rule(CHAT, "cerveza", "🍾")
    await servicio.move_rule(a.id, -1)
    assert [r.id for r in await servicio.list_rules(CHAT)] == [a.id]


async def test_borrar_una_regla_la_saca_del_indice(servicio: RuleService) -> None:
    regla = await servicio.add_rule(CHAT, "cerveza", "🍾")
    await servicio.delete_rule(regla.id)
    config = servicio.get(CHAT)
    assert config is not None
    assert config.index.match(["cerveza"]) == []


async def test_el_cooldown_del_grupo_se_hereda_en_las_reglas_compiladas(
    servicio: RuleService,
) -> None:
    await servicio.add_rule(CHAT, "cerveza", "🍾")
    await servicio.set_cooldown(CHAT, 90)
    config = servicio.get(CHAT)
    assert config is not None
    assert config.index.match(["cerveza"])[0].cooldown_s == 90


async def test_una_regla_desactivada_no_entra_en_el_indice(servicio: RuleService) -> None:
    regla = await servicio.add_rule(CHAT, "cerveza", "🍾")
    await servicio.disable_rule(regla.id, "emoji_rechazado_por_el_grupo")
    config = servicio.get(CHAT)
    assert config is not None
    assert config.index.match(["cerveza"]) == []


async def test_preload_carga_todos_los_grupos(
    session_factory: async_sessionmaker[AsyncSession], servicio: RuleService
) -> None:
    await servicio.add_rule(CHAT, "cerveza", "🍾")
    otro = RuleService(session_factory)
    assert otro.get(CHAT) is None
    await otro.preload()
    config = otro.get(CHAT)
    assert config is not None
    assert config.index.match(["cerveza"])


async def test_reset_counters_pone_los_contadores_a_cero(servicio: RuleService) -> None:
    regla = await servicio.add_rule(CHAT, "cerveza", "🍾")
    async with servicio.session_factory() as session:
        fila = await session.get(type(regla), regla.id)
        assert fila is not None
        fila.hit_count = 42
        await session.commit()
    await servicio.reset_counters(CHAT)
    reglas = await servicio.list_rules(CHAT)
    assert reglas[0].hit_count == 0

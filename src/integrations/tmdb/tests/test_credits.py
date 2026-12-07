from films.models import Credit
from integrations.tmdb.endpoint_schemas import (
    CREW_JOB_ROLES,
    MAX_CAST,
    TmdbCredits,
    collapse_credits,
)


def cast(person_id, order, character="", name=None):
    return {
        "id": person_id,
        "name": name or f"Actor {person_id}",
        "character": character,
        "order": order,
    }


def crew(person_id, job, name=None):
    return {"id": person_id, "name": name or f"Crew {person_id}", "job": job}


def collapse(cast_credits=(), crew_credits=()):
    credits = TmdbCredits.model_validate(
        {"cast": list(cast_credits), "crew": list(crew_credits)}
    )
    return [
        (c.person.id, c.role, c.character, c.billing_order)
        for c in collapse_credits(credits)
    ]


def test_crew_jobs_map_onto_credit_roles():
    assert set(CREW_JOB_ROLES.values()) <= set(Credit.Role.values)


def test_key_crew_jobs_are_kept_and_others_dropped():
    assert collapse(
        crew_credits=[
            crew(1, "Director"),
            crew(2, "Director of Photography"),
            crew(3, "Executive Producer"),
            crew(4, "Gaffer"),
        ]
    ) == [(1, "director", "", None), (2, "cinematographer", "", None)]


def test_only_the_top_billed_cast_is_kept():
    credits = collapse(cast(i, order=i) for i in reversed(range(MAX_CAST + 5)))

    assert [person_id for person_id, *_ in credits] == list(range(MAX_CAST))


def test_an_actor_playing_several_characters_is_one_credit():
    assert collapse(
        [
            cast(1, order=3, character="Sherman Klump"),
            cast(1, order=0, character="Buddy Love"),
            cast(2, order=1, character=None),
        ]
    ) == [(1, "actor", "Buddy Love / Sherman Klump", 0), (2, "actor", "", 1)]


def test_several_writing_jobs_are_one_writer_credit():
    assert collapse(crew_credits=[crew(1, "Screenplay"), crew(1, "Story")]) == [
        (1, "writer", "", None)
    ]


def test_one_person_can_hold_several_roles():
    assert collapse(
        [cast(1, order=0, character="Himself")],
        [crew(1, "Director"), crew(1, "Writer")],
    ) == [
        (1, "actor", "Himself", 0),
        (1, "director", "", None),
        (1, "writer", "", None),
    ]

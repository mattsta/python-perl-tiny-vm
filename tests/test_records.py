"""The classes with methods made on first use behave as those of the standard library."""

from __future__ import annotations

import copy
import dataclasses
import inspect
import pickle
from collections.abc import Callable
from dataclasses import field
from typing import ClassVar

import pytest

from python_perl_tiny_vm.safe_expression import bytecode, records


@records.dataclass(frozen=True, slots=True)
class Point:
    x: int
    y: int = 2
    names: list[str] = field(default_factory=list)
    kinds: ClassVar[int] = 3

    def moved(self) -> Point:
        return dataclasses.replace(self, x=self.x + 1)


@records.dataclass(slots=True)
class Base:
    first: int
    total: int = field(init=False)

    def __post_init__(self) -> None:
        self.total = self.first * 2


@records.dataclass(slots=True)
class Child(Base):
    second: str = "b"

    def shown(self) -> str:
        return f"{super().__repr__()}!"


@records.dataclass(eq=False)
class Plain:
    size: int = 1
    items: dict[str, int] = field(default_factory=dict, repr=False)


def test_values_and_defaults() -> None:
    point = Point(1)
    assert (point.x, point.y, point.names, Point.kinds) == (1, 2, [], 3)
    assert Point(1).names is not Point(1).names
    assert repr(point) == "Point(x=1, y=2, names=[])"
    assert point == Point(1, 2) != Point(2)
    assert point.moved() == Point(2)


def test_a_method_is_made_when_it_is_first_used() -> None:
    @records.dataclass(slots=True)
    class Fresh:
        value: int

    stand_in = vars(Fresh)["__init__"]
    assert Fresh(1).value == 1
    assert vars(Fresh)["__init__"] is not stand_in
    assert Fresh(value=2).value == 2
    assert list(inspect.signature(Fresh).parameters) == ["value"]


def test_wrong_arguments() -> None:
    with pytest.raises(TypeError, match="missing 1 required positional argument: 'x'"):
        Point()  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="unexpected keyword argument 'z'"):
        Point(1, z=1)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "change",
    [
        lambda point: setattr(point, "x", 5),
        lambda point: delattr(point, "x"),
        lambda point: setattr(point, "unknown", 5),
    ],
)
def test_frozen_objects_refuse_changes(change: Callable[[Point], None]) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        change(Point(1))


def test_inheritance_and_fields_without_an_argument() -> None:
    child = Child(3)
    assert (child.first, child.total, child.second) == (3, 6, "b")
    assert Child.__match_args__ == ("first", "second")
    # as in the standard library, the method of the base class knows its own fields
    assert child.shown() == "Child(first=3, total=6)!"
    assert repr(child) == "Child(first=3, total=6, second='b')"
    assert [item.name for item in dataclasses.fields(Child)] == [
        "first",
        "total",
        "second",
    ]
    with pytest.raises(TypeError, match="init=False"):
        dataclasses.replace(child, total=1)
    with pytest.raises(TypeError, match="unhashable"):
        hash(child)


def test_a_class_without_slots_and_comparison() -> None:
    plain = Plain()
    assert Plain.size == 1
    assert repr(plain) == "Plain(size=1)"
    assert plain != Plain()
    assert hash(plain) == object.__hash__(plain)


@pytest.mark.parametrize("value", [Point(1, 5, ["a"]), Child(4), Plain(2)])
def test_copies(value: object) -> None:
    for same in (
        copy.copy(value),
        copy.deepcopy(value),
        pickle.loads(pickle.dumps(value)),
    ):
        assert repr(same) == repr(value)


def test_instructions_are_records() -> None:
    first = bytecode.Move("r1", "r0")
    assert first == bytecode.Move(target="r1", source="r0")
    assert hash(first) == hash(bytecode.Move("r1", "r0"))
    assert repr(first) == "Move(target='r1', source='r0')"
    assert copy.replace(first, source="$x").source == "$x"
    assert records.default_of(bytecode.RegexMatch, "flags") == ""
    assert records.default_of(bytecode.RegexMatch, "pattern") is dataclasses.MISSING

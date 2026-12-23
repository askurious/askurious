"""The key figures of a flow (app/flow_counts.py): experimental conditions without shuffled orders, possible courses with
conditions on the same question read together, branches without repeated conditions. The flow below is that of a real
questionnaire: until 2026-12 the editor showed 69,120 conditions and 17.7 million paths for it."""

from app import flow, flow_counts

USES = {"item": 1, "op": "eq", "value": "1"}  # "Haben Sie schon einmal ein KI-Tool genutzt?" ja
NOT_USES = {"item": 1, "op": "eq", "value": "2"}
THESIS = {"item": 2, "op": "eq", "value": "1"}  # "Haben Sie eine wissenschaftliche Arbeit verfasst?" ja
CHOICES = {1: ["1", "2"], 2: ["1", "2"]}  # both required


def block(n):
    return {"t": "block", "block": n}


def branch(bid, cond, *children):
    return {"t": "branch", "id": bid, "cond": cond, "children": list(children)}


def rand(rid, k, shuffle, *children):
    return {"t": "rand", "id": rid, "code": rid.upper(), "k": k, "shuffle": shuffle, "children": list(children)}


def survey_flow():
    part_a = rand("rot_a", 4, True, block(10), block(11),
                  branch("g4", USES, block(12), rand("scenario", 1, False, block(13), block(14)), block(15)),
                  branch("g10", USES, block(16), branch("thesis", THESIS, block(17), block(18))))
    part_b = [block(20), rand("rot_b", 6, True, *[block(n) for n in range(21, 27)]), block(27)]
    return {"t": "root", "children": [
        block(1), block(2), branch("users", USES, block(3)), branch("others", NOT_USES, block(4)), block(5),
        branch("assign", USES, rand("teil", 1, False, branch("a", USES, part_a), branch("b", USES, *part_b))),
        {"t": "split", "id": "s"}]}


def test_a_real_flow():
    tree = survey_flow()
    assert flow_counts.combinations(tree) == 3  # A with the simple scenario, A with the complex one, B
    assert flow_counts.rotations(tree) == [("ROT_A", 24), ("ROT_B", 720)]
    # A: 24 orders x 2 scenarios x thesis or not; B: 720 orders; who uses no AI: 1
    assert flow_counts.courses(tree, CHOICES, flow.holds) == 24 * 2 * 2 + 720 + 1
    assert flow_counts.real_branches(tree) == 4  # the guards inside "assign" repeat it


def test_an_optional_question_adds_the_course_without_an_answer():
    tree = survey_flow()
    assert flow_counts.courses(tree, {**CHOICES, 1: ["1", "2", None]}, flow.holds) == 24 * 2 * 2 + 720 + 2


def test_conditions_on_other_questions_count_as_independent():
    age = {"item": 9, "op": "lt", "value": "18"}  # a number: either way
    tree = {"t": "root", "children": [branch("x", age, block(1)), branch("y", age, block(2))]}
    assert flow_counts.courses(tree, CHOICES, flow.holds) == 4  # an upper bound: both read the same answer
    assert flow_counts.real_branches(tree) == 2


def test_else_and_shuffled_subsets():
    tree = {"t": "root", "children": [
        branch("b", USES, block(1)), {"t": "else", "id": "x", "of": "b", "children": [block(2), block(3)]},
        rand("r", 2, True, block(4), block(5), block(6))]}
    assert flow_counts.courses(tree, CHOICES, flow.holds) == 2 * 3 * 2  # then or else, 3 pairs in 2 orders each
    assert flow_counts.combinations(tree) == 3  # the pairs; their order is no condition
    assert flow_counts.rotations(tree) == [("R", 2)]


def test_a_huge_flow_falls_back_to_a_bound():
    many = [branch(f"b{i}", {"item": 100 + i, "op": "eq", "value": "1"}, block(i)) for i in range(12)]
    choices = {100 + i: ["1", "2", "3"] for i in range(12)}
    assert flow_counts.courses({"t": "root", "children": many}, choices, flow.holds) == 2 ** 12

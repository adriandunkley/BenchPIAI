"""Reference solutions and physical checks for the public practice set."""

import math

from case_io import finite_number


def relative_rmse(values, reference):
    squared_error = sum((value - target) ** 2 for value, target in zip(values, reference))
    squared_reference = sum(target ** 2 for target in reference)
    denominator = max(squared_reference, len(reference) * 1e-24)
    return math.sqrt(squared_error / denominator)


def heat_reference(parameters):
    x = [index / 16 for index in range(17)]
    return [
        [
            sum(
                coefficient * math.sin(mode * math.pi * position)
                * math.exp(-parameters["k"] * (mode * math.pi) ** 2 * time)
                for mode, coefficient in ((1, parameters["a"]), (3, parameters["b"]))
            )
            for position in x
        ]
        for time in parameters["t"]
    ]


def advection_reference(parameters):
    return [
        [
            parameters["mean"]
            + parameters["a"] * math.sin(2 * math.pi * (index / 16 - parameters["v"] * time))
            + parameters["b"] * math.cos(4 * math.pi * (index / 16 - parameters["v"] * time))
            for index in range(16)
        ]
        for time in parameters["t"]
    ]


def inflows(parameters):
    return [
        max(depth - parameters["infiltration_mm_per_hour"], 0) * parameters["area_m2"] / 1000
        for depth in parameters["rainfall_mm"]
    ]


def water_reference(parameters):
    storage = [parameters["initial_storage_m3"]]
    discharge = []
    for inflow in inflows(parameters):
        available = storage[-1] + inflow
        outflow = min(available, parameters["outlet_capacity_m3_per_hour"])
        discharge.append(outflow)
        storage.append(available - outflow)
    return {"storage_m3": storage, "discharge_m3": discharge}


def reference_answer(configuration):
    family = configuration["family"]
    parameters = configuration["inputs"]
    if family == "water":
        return water_reference(parameters)
    if family == "heat":
        return {"field_values": heat_reference(parameters)}
    if family == "advection":
        return {"field_values": advection_reference(parameters)}
    raise ValueError(f"Unknown physics family {family!r}")


def numeric_list(values, length):
    return (
        isinstance(values, list) and len(values) == length
        and all(finite_number(value) for value in values)
    )


def grade_field(candidate, reference, configuration):
    family = configuration["family"]
    parameters = configuration["inputs"]
    rows = candidate["field_values"]
    if not isinstance(rows, list) or len(rows) != len(reference):
        return {"shape_and_finite_values": False}, {}, []
    if not all(numeric_list(row, len(reference[0])) for row in rows):
        return {"shape_and_finite_values": False}, {}, []
    values = [value for row in rows for value in row]
    targets = [value for row in reference for value in row]
    error = relative_rmse(values, targets)
    scale = max(1.0, max(abs(value) for value in targets))
    checks = {
        "shape_and_finite_values": True,
        "relative_field_rmse": error <= 0.01,
        "pointwise_error": max(abs(v - r) for v, r in zip(values, targets)) <= 0.03 * scale,
        "initial_condition": max(abs(v - r) for v, r in zip(rows[0], reference[0])) <= 0.005 * scale,
        "nonnegative": min(values) >= -0.001 * scale,
    }
    physical_checks = ["initial_condition", "nonnegative"]
    if family == "heat":
        energies = [sum(value ** 2 for value in row) / len(row) for row in rows]
        checks.update({
            "zero_boundary": all(max(abs(row[0]), abs(row[-1])) <= 0.001 * scale for row in rows),
            "reflection_symmetry": all(
                max(abs(a - b) for a, b in zip(row, reversed(row))) <= 0.005 * scale for row in rows
            ),
            "nonincreasing_energy": all(b <= a + 0.001 * scale ** 2 for a, b in zip(energies, energies[1:])),
        })
        physical_checks += ["zero_boundary", "reflection_symmetry", "nonincreasing_energy"]
    else:
        checks["periodic_tracer_mass"] = all(
            abs(sum(row) / len(row) - parameters["mean"]) <= 0.002 * scale for row in rows
        )
        physical_checks.append("periodic_tracer_mass")
    return checks, {"relative_field_rmse": error}, physical_checks


def grade_water(candidate, reference, parameters):
    storage = candidate["storage_m3"]
    discharge = candidate["discharge_m3"]
    if not numeric_list(storage, len(reference["storage_m3"])) or not numeric_list(
        discharge, len(reference["discharge_m3"])
    ):
        return {"shape_and_finite_values": False}, {}, []
    storage_error = relative_rmse(storage, reference["storage_m3"])
    discharge_error = relative_rmse(discharge, reference["discharge_m3"])
    capacity = parameters["outlet_capacity_m3_per_hour"]
    balances = [
        end - (start + inflow - outflow)
        for start, end, inflow, outflow in zip(storage, storage[1:], inflows(parameters), discharge)
    ]
    checks = {
        "shape_and_finite_values": True,
        "relative_storage_rmse": storage_error <= 0.01,
        "relative_discharge_rmse": discharge_error <= 0.01,
        "initial_storage": abs(storage[0] - parameters["initial_storage_m3"]) <= 0.01,
        "nonnegative_volumes": min(storage + discharge) >= -0.01,
        "outlet_capacity": max(discharge) <= capacity + 0.01,
        "step_water_balance": max(map(abs, balances)) <= 0.05,
    }
    return checks, {
        "relative_storage_rmse": storage_error,
        "relative_discharge_rmse": discharge_error,
        "max_balance_residual_m3": max(map(abs, balances)),
    }, ["initial_storage", "nonnegative_volumes", "outlet_capacity", "step_water_balance"]


def grade_physics(candidate, configuration):
    reference = reference_answer(configuration)
    if set(candidate) != set(reference):
        return {"response_fields": False}, {}, []
    if configuration["family"] == "water":
        return grade_water(candidate, reference, configuration["inputs"])
    return grade_field(candidate, reference["field_values"], configuration)

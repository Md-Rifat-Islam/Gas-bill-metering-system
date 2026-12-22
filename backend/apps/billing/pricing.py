"""
Single place that decides which price and service charge a new bill gets,
so single Create Bill and Bulk Create cannot disagree.
"""


def resolve_pricing(unit):
    """Package order: unit, then building, then project."""
    building = unit.building
    project = building.project
    package = (
        unit.package
        or building.default_package
        or (project.default_package if project else None)
    )
    kg = bool(package and package.unit_type == 'kg' and package.conversion_factor)
    return {
        'package_name': package.name if package else None,
        'unit_price': package.per_unit_cost if package else 0,
        'conversion_factor': package.conversion_factor if kg else None,
    }


def service_terms(project):
    """A project charges EITHER a fixed amount OR a percentage, never both."""
    if not project:
        return {'service_charge': 0, 'percentage_rate': 0}
    if project.service_charge_type == 'percent':
        return {'service_charge': 0, 'percentage_rate': project.service_charge_percentage}
    return {'service_charge': project.service_charge, 'percentage_rate': 0}

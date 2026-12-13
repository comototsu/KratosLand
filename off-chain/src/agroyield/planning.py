"""Offline forest, equipment, budget, and participation planning model."""

from __future__ import annotations

import copy
import math
from typing import Any

from .parametric_budget import calculate_parametric_budget, default_cost_model, validate_cost_model


PARTICIPATION_UNIT_USD = 5.0

PROCESS_STAGES = [
    ("receiving", "Recepción"),
    ("cleaning", "Limpieza"),
    ("drying", "Secado"),
    ("breaking", "Quebrado"),
    ("separation", "Separación"),
    ("milling", "Molienda"),
    ("classification", "Clasificación"),
    ("refining", "Refinamiento"),
    ("packaging", "Envasado"),
]

FACILITY_COST_FIELDS = {
    "structure": "Estructura",
    "roof": "Cubierta",
    "enclosures": "Cerramientos",
    "industrial_floor": "Piso industrial",
    "foundations": "Fundaciones",
    "electrical": "Instalación eléctrica",
    "sanitary": "Instalación sanitaria",
    "ventilation": "Ventilación",
    "fire_protection": "Protección contra incendios",
    "special_installations": "Instalaciones especiales",
    "materials": "Materiales",
    "construction_labor": "Mano de obra de obra civil",
    "technical_direction": "Dirección técnica",
    "contingency": "Contingencia de obra",
}


def _default_facilities() -> list[dict[str, Any]]:
    spaces = [
        ("receiving", "Descarga, pesaje e inspección", "receiving_cleaning", 60, 40, 100, 6, None, "no aplica"),
        ("raw_storage", "Depósito de vainas / materia prima", "storage_transport", 90, 0, 0, 6, 50, "raw"),
        ("cleaning", "Limpieza y recepción industrial", "receiving_cleaning", 35, 0, 0, 5, None, "no aplica"),
        ("drying", "Secado y acondicionamiento", "drying", 35, 0, 0, 5, None, "no aplica"),
        ("breaking", "Quebrado", "breaking_separation", 30, 0, 0, 5, None, "no aplica"),
        ("separation", "Separación de pulpa y semillas", "breaking_separation", 30, 0, 0, 5, None, "no aplica"),
        ("milling", "Molienda", "milling_industrialization", 55, 0, 0, 5, None, "no aplica"),
        ("classification", "Clasificación y refinamiento", "milling_industrialization", 25, 0, 0, 5, None, "no aplica"),
        ("packaging", "Envasado y expedición", "packaging_storage", 40, 40, 80, 5, None, "no aplica"),
        ("flour_storage", "Depósito de harina", "packaging_storage", 40, 0, 0, 4, 15, "flour"),
        ("seed_storage", "Depósito de semillas", "packaging_storage", 25, 0, 0, 4, 7.5, "seeds"),
        ("byproduct_storage", "Depósito de subproductos y residuos recuperables", "packaging_storage", 18, 0, 0, 4, None, "byproducts"),
        ("laboratory", "Laboratorio de control de calidad", "certifications_quality", 18, 0, 0, 3, None, "no aplica"),
        ("offices", "Oficinas administrativas y comerciales", "administration_technology", 25, 0, 0, 3, None, "no aplica"),
        ("staff_services", "Vestuarios, sanitarios y comedor", "labor", 40, 0, 0, 3, None, "no aplica"),
        ("workshop", "Taller y depósito de herramientas/repuestos", "maintenance_spares", 25, 0, 0, 4, None, "no aplica"),
        ("electrical_room", "Sala de tableros eléctricos", "industrial_facilities", 12, 0, 0, 3, None, "no aplica"),
        ("circulation", "Circulación interior y separación higiénica", "industrial_facilities", 77, 0, 0, 5, None, "no aplica"),
    ]
    return [
        {
            "id": code,
            "name": name,
            "budget_area": area,
            "covered_m2": covered,
            "semi_covered_m2": semi,
            "outdoor_m2": outdoor,
            "clear_height_m": height,
            "storage_capacity_t": storage,
            "storage_role": role,
            "floor_type": "Pendiente de especificación por cargas y uso",
            "floor_load_kg_m2": None,
            "ventilation": "Pendiente de ingeniería",
            "humidity_control": "Pendiente de mediciones y diseño",
            "pest_protection": "Plan de manejo integrado pendiente",
            "fire_protection": "Diseño y habilitación pendientes",
            "storage_system": "Pendiente de selección (granel, pallets o big bags)",
            "inventory_rotation": "FEFO/FIFO a definir según producto y vida útil",
            "contamination_control": "Segregación y limpieza a definir con responsable de calidad",
            "handling_equipment": "Pendiente de layout y validación de carga",
            "flow_notes": "Área de referencia preliminar; validar flujo sanitario y maquinaria.",
            "active_construction_alternative_id": "base",
            "construction_alternatives": [{
                "id": "base",
                "name": "Base",
                "method": "Pendiente de definir",
                "quote_status": "Pendiente de cotización",
                "notes": "Ingresar método constructivo y costos cotizados.",
                "costs_usd": {key: None for key in FACILITY_COST_FIELDS},
            }],
            "costs_usd": {key: None for key in FACILITY_COST_FIELDS},
        }
        for code, name, area, covered, semi, outdoor, height, storage, role in spaces
    ]


def _default_site_services() -> list[dict[str, Any]]:
    entries = [
        ("water", "Abastecimiento y red de agua", "industrial_facilities"),
        ("electrical", "Acometida, tableros y distribución eléctrica", "industrial_facilities"),
        ("lighting", "Iluminación industrial y exterior", "industrial_facilities"),
        ("fire", "Sistema de detección y protección contra incendios", "industrial_facilities"),
        ("ventilation", "Ventilación y renovación de aire", "industrial_facilities"),
        ("dust", "Aspiración y filtrado de polvo", "industrial_facilities"),
        ("waste", "Tratamiento y disposición de residuos", "industrial_facilities"),
        ("roads", "Estacionamiento, playa de maniobras y circulación", "access_roads"),
        ("perimeter", "Cerramiento y seguridad perimetral", "access_roads"),
        ("external-lab", "Análisis especializados externos", "certifications_quality"),
    ]
    return [
        {
            "id": code,
            "name": name,
            "specifications": (
                "Análisis microbiológicos y ensayos especializados para contratar según plan de calidad; métodos y frecuencia pendientes."
                if code == "external-lab"
                else "Pendiente de relevamiento, ingeniería y/o cotización; no se presume capacidad."
            ),
            "capacity": None,
            "capacity_unit": "",
            "mode": "Por evaluar",
            "budget_area": area,
            "capex_usd": None,
            "opex_usd_year": None,
            "provider": "",
            "quote_status": "Pendiente de cotización",
            "notes": "",
        }
        for code, name, area in entries
    ]


def _default_workforce() -> list[dict[str, Any]]:
    roles = [
        ("management", "Dirección y administración", "Permanente"),
        ("technical", "Responsable técnico de planta", "Permanente"),
        ("forest-survey", "Relevamiento forestal", "Estacional"),
        ("harvesting", "Operadores de recolección", "Estacional"),
        ("drivers", "Choferes y logística", "Estacional"),
        ("plant-operators", "Operadores de maquinaria", "Permanente"),
        ("industrial", "Operarios industriales", "Estacional"),
        ("maintenance", "Técnicos de mantenimiento", "Permanente"),
        ("quality", "Responsable y auxiliares de calidad", "Permanente"),
        ("warehouse", "Personal de depósito", "Estacional"),
        ("packaging", "Personal de envasado", "Estacional"),
        ("commercial", "Personal comercial", "Permanente"),
    ]
    return [
        {
            "id": role_id,
            "role": role,
            "employment_type": employment,
            "quantity": None,
            "hours_per_week": 40,
            "monthly_salary_usd": None,
            "social_charges_pct": None,
            "months_per_year": 12 if employment == "Permanente" else 3,
            "source": "Pendiente de validación laboral y cotización",
        }
        for role_id, role, employment in roles
    ]

BUDGET_AREAS = [
    ("engineering_studies", "Ingeniería y estudios"),
    ("forest_survey", "Relevamiento forestal"),
    ("forest_conservation", "Manejo y conservación del bosque"),
    ("access_roads", "Accesos y caminos"),
    ("harvesting_machinery", "Maquinaria de recolección"),
    ("storage_transport", "Acopio y transporte"),
    ("industrial_facilities", "Instalaciones industriales"),
    ("receiving_cleaning", "Recepción y limpieza"),
    ("drying", "Secado"),
    ("breaking_separation", "Quebrado y separación"),
    ("milling_industrialization", "Molienda e industrialización"),
    ("packaging_storage", "Envasado y almacenamiento"),
    ("labor", "Mano de obra"),
    ("energy_fuel_services", "Energía, combustible y servicios"),
    ("maintenance_spares", "Mantenimiento y repuestos"),
    ("certifications_quality", "Certificaciones y calidad"),
    ("marketing_logistics", "Comercialización y logística"),
    ("administration_technology", "Administración y tecnología"),
    ("working_capital", "Capital de trabajo"),
    ("contingency", "Fondo de contingencia"),
]


def _machine(code: str, name: str, stage: str, area: str, function: str) -> dict[str, Any]:
    process_stage_by_code = {
        "REC-HOPPER": "receiving",
        "REC-CONVEYOR": "receiving",
        "REC-SCREEN": "cleaning",
        "REC-ASPIRE": "cleaning",
        "REC-DESTONER": "cleaning",
        "REC-CLASSIFIER": "cleaning",
        "DRY-DRYER": "drying",
        "DRY-AIR": "drying",
        "SEP-CRUSHER": "breaking",
        "SEP-SCREENS": "separation",
        "SEP-PNEUMATIC": "separation",
        "SEP-SEEDS": "separation",
        "MIL-HAMMER": "milling",
        "MIL-LOW-SPEED": "milling",
        "MIL-PULVERIZER": "refining",
        "MIL-SIEVES": "classification",
        "MIL-REFINER": "refining",
        "PKG-DOSER": "packaging",
        "PKG-PACKER": "packaging",
        "PKG-SEALER": "packaging",
        "PKG-METAL": "packaging",
    }
    facility_by_code = {
        "HAR-SWEEPER": "receiving",
        "HAR-VACUUM": "receiving",
        "HAR-SUCTION": "receiving",
        "HAR-PRESEPARATOR": "receiving",
        "HAR-HOPPER": "receiving",
        "HAR-CONTAINERS": "raw_storage",
        "LOG-TRACTOR": "raw_storage",
        "LOG-TRAILER": "raw_storage",
        "LOG-BIGBAGS": "raw_storage",
        "LOG-TRUCK": "receiving",
        "LOG-FORKLIFT": "raw_storage",
        "LOG-LOADER": "raw_storage",
        "LOG-WEIGH": "receiving",
        "REC-HOPPER": "receiving",
        "REC-CONVEYOR": "cleaning",
        "REC-SCREEN": "cleaning",
        "REC-ASPIRE": "cleaning",
        "REC-DESTONER": "cleaning",
        "REC-CLASSIFIER": "cleaning",
        "DRY-DRYER": "drying",
        "DRY-AIR": "drying",
        "DRY-CONTROL": "drying",
        "DRY-METERS": "drying",
        "SEP-CRUSHER": "breaking",
        "SEP-SCREENS": "separation",
        "SEP-PNEUMATIC": "separation",
        "SEP-SEEDS": "separation",
        "MIL-HAMMER": "milling",
        "MIL-LOW-SPEED": "milling",
        "MIL-PULVERIZER": "classification",
        "MIL-SIEVES": "classification",
        "MIL-REFINER": "classification",
        "MIL-THERMAL": "milling",
        "PKG-DOSER": "packaging",
        "PKG-PACKER": "packaging",
        "PKG-SEALER": "packaging",
        "PKG-METAL": "packaging",
        "PKG-SCALES": "packaging",
        "PKG-DUST": "packaging",
        "PKG-SILO": "flour_storage",
        "QA-LAB": "laboratory",
        "QA-MOISTURE": "laboratory",
        "QA-GRANULOMETRY": "laboratory",
        "QA-SAMPLER": "laboratory",
        "QA-BALANCE": "laboratory",
        "QA-FOREIGN": "laboratory",
    }
    return {
        "id": code.lower().replace("_", "-"),
        "code": code,
        "name": name,
        "category": stage,
        "stage": stage,
        "function": function,
        "specifications": "Pendiente de dimensionamiento y validación técnica",
        "capacity_kg_h": None,
        "capacity_kg_ha_day": None,
        "process_stage": process_stage_by_code.get(code, ""),
        "include_in_capacity": "No",
        "include_in_collection_capacity": "No",
        "facility_id": facility_by_code.get(code, ""),
        "installation_area_m2": None,
        "dimensions": "",
        "weight_kg": None,
        "construction_material": "",
        "installation_requirements": "",
        "complementary_equipment": "",
        "power_supply": "",
        "energy_kwh_t": None,
        "power_kw": None,
        "fuel_l_h": None,
        "operators_required": None,
        "quantity": 1,
        "budget_area": area,
        "unit_price_usd": None,
        "transport_usd": None,
        "import_usd": None,
        "installation_usd": None,
        "commissioning_usd": None,
        "annual_maintenance_usd": None,
        "annual_lease_usd": None,
        "service_usd_per_t": None,
        "actual_paid_usd": 0,
        "useful_life_years": None,
        "provider": "",
        "country": "",
        "commercial_url": "",
        "quote_status": "Pendiente de cotización",
        "acquisition_mode": "Por evaluar",
        "status": "Pendiente",
        "quotes": [],
    }


def _default_machinery() -> list[dict[str, Any]]:
    entries = [
        ("SUR-DRONE", "Drone de relevamiento", "Relevamiento y manejo forestal", "forest_survey", "Registro aéreo de cobertura y accesos; sujeto a permisos."),
        ("SUR-GPS", "GPS de precisión", "Relevamiento y manejo forestal", "forest_survey", "Georreferenciación de sectores y puntos de muestreo."),
        ("SUR-INVENTORY", "Kit de inventario forestal", "Relevamiento y manejo forestal", "forest_survey", "Medición de parcelas, árboles y estado sanitario."),
        ("FOR-CHAINSAW", "Motosierra para intervención autorizada", "Manejo forestal", "forest_conservation", "Uso únicamente con autorización y plan de manejo."),
        ("FOR-PRUNING", "Herramientas de poda selectiva", "Manejo forestal", "forest_conservation", "Poda selectiva autorizada; no contempla desmonte."),
        ("FOR-SHREDDER", "Trituradora de restos vegetales", "Manejo forestal", "forest_conservation", "Gestión de restos vegetales en intervenciones autorizadas."),
        ("FOR-BRUSHCUTTER", "Desmalezadora de mantenimiento selectivo", "Manejo forestal", "forest_conservation", "Mantenimiento puntual, evitando transformación del bosque."),
        ("ROAD-MAINT", "Equipo de mantenimiento de caminos", "Accesos y caminos", "access_roads", "Mejora localizada de accesos existentes."),
        ("HAR-SWEEPER", "Barredora recolectora de vainas", "Recolección", "harvesting_machinery", "Compatibilidad con vainas y bosque natural pendiente de prueba."),
        ("HAR-VACUUM", "Recolectora por aspiración", "Recolección", "harvesting_machinery", "Capacidad, selectividad y pérdidas pendientes de ensayo."),
        ("HAR-SUCTION", "Equipo de succión industrial", "Recolección", "harvesting_machinery", "Evaluar potencia, filtrado y adaptación al terreno."),
        ("HAR-PRESEPARATOR", "Separador preliminar de tierra y residuos", "Recolección", "harvesting_machinery", "Separación en campo; eficiencia pendiente de validación."),
        ("HAR-HOPPER", "Tolva móvil de cosecha", "Recolección", "harvesting_machinery", "Acopio móvil por sector."),
        ("HAR-CONTAINERS", "Contenedores de cosecha", "Recolección", "harvesting_machinery", "Cantidad y formato según logística."),
        ("LOG-TRACTOR", "Tractor agrícola", "Acopio y transporte", "storage_transport", "Tracción y operación de acoplados o implementos compatibles."),
        ("LOG-TRAILER", "Acoplado de transporte", "Acopio y transporte", "storage_transport", "Capacidad según distancia y ciclo de recolección."),
        ("LOG-BIGBAGS", "Big bags para cosecha y transporte", "Acopio y transporte", "storage_transport", "Volumen, protección y manipulación según logística."),
        ("LOG-TRUCK", "Camión de transporte", "Acopio y transporte", "storage_transport", "Evaluar compra, alquiler o flete contratado."),
        ("LOG-FORKLIFT", "Autoelevador", "Acopio y transporte", "storage_transport", "Movimiento de pallets y big bags."),
        ("LOG-LOADER", "Cargador frontal", "Acopio y transporte", "storage_transport", "Dimensionar según patio y contenedores."),
        ("LOG-WEIGH", "Sistema de pesaje", "Acopio y transporte", "storage_transport", "Trazabilidad de pesos de recepción y despacho."),
        ("REC-HOPPER", "Tolva de recepción industrial", "Recepción y limpieza", "receiving_cleaning", "Recepción y dosificación de materia prima."),
        ("REC-CONVEYOR", "Cintas transportadoras", "Recepción y limpieza", "receiving_cleaning", "Transporte entre equipos; longitudes por layout."),
        ("REC-SCREEN", "Zaranda vibratoria", "Recepción y limpieza", "receiving_cleaning", "Separación preliminar por tamaño."),
        ("REC-ASPIRE", "Aspirador industrial", "Recepción y limpieza", "receiving_cleaning", "Extracción controlada de polvo y fracciones livianas."),
        ("REC-DESTONER", "Deschinadora", "Recepción y limpieza", "receiving_cleaning", "Remoción de material mineral."),
        ("REC-CLASSIFIER", "Limpiadora y clasificadora", "Recepción y limpieza", "receiving_cleaning", "Limpieza y clasificación de vainas."),
        ("DRY-DRYER", "Secadero industrial", "Secado", "drying", "Dimensionamiento pendiente de humedad y caudal medidos."),
        ("DRY-AIR", "Sistema de circulación de aire", "Secado", "drying", "Caudal, temperatura y consumo pendientes de ingeniería."),
        ("DRY-CONTROL", "Controlador de temperatura y humedad", "Secado", "drying", "Monitoreo y control de condiciones del proceso."),
        ("DRY-METERS", "Instrumentos de humedad y temperatura", "Secado", "drying", "Medición de materia prima y producto."),
        ("SEP-CRUSHER", "Quebradora regulable", "Quebrado y separación", "breaking_separation", "Ajuste de apertura según producto y pruebas."),
        ("SEP-SCREENS", "Zarandas multicapa", "Quebrado y separación", "breaking_separation", "Clasificación de pulpa, semillas y fracciones."),
        ("SEP-PNEUMATIC", "Separador neumático", "Quebrado y separación", "breaking_separation", "Separación de fracciones por propiedades aerodinámicas."),
        ("SEP-SEEDS", "Clasificadora de semillas", "Quebrado y separación", "breaking_separation", "Línea de semillas; producto y mercado por validar."),
        ("MIL-HAMMER", "Molino de martillos", "Molienda e industrialización", "milling_industrialization", "Alternativa de molienda; granulometría por especificar."),
        ("MIL-LOW-SPEED", "Molino de baja velocidad", "Molienda e industrialización", "milling_industrialization", "Alternativa a comparar mediante pruebas de producto."),
        ("MIL-PULVERIZER", "Pulverizador", "Molienda e industrialización", "milling_industrialization", "Etapa de refinado según especificación de harina."),
        ("MIL-SIEVES", "Tamices industriales", "Molienda e industrialización", "milling_industrialization", "Control de granulometría."),
        ("MIL-REFINER", "Sistema de refinamiento", "Molienda e industrialización", "milling_industrialization", "Necesidad según línea de producto elegida."),
        ("MIL-THERMAL", "Equipo de tratamiento térmico", "Molienda e industrialización", "milling_industrialization", "Solo si el proceso y los requisitos sanitarios lo justifican."),
        ("PKG-DOSER", "Dosificadora", "Envasado y almacenamiento", "packaging_storage", "Dosificación de producto final."),
        ("PKG-PACKER", "Envasadora", "Envasado y almacenamiento", "packaging_storage", "Formato y capacidad según canales comerciales."),
        ("PKG-SEALER", "Selladora", "Envasado y almacenamiento", "packaging_storage", "Cierre del envase."),
        ("PKG-METAL", "Detector de metales", "Envasado y almacenamiento", "packaging_storage", "Control de calidad según análisis de peligros."),
        ("PKG-SCALES", "Básculas de producción", "Envasado y almacenamiento", "packaging_storage", "Pesaje de producto y despacho."),
        ("PKG-DUST", "Colector de polvo", "Envasado y almacenamiento", "packaging_storage", "Control de polvo y seguridad industrial."),
        ("PKG-SILO", "Silos y almacenamiento", "Envasado y almacenamiento", "packaging_storage", "Capacidad y condiciones de conservación por definir."),
        ("QA-MOISTURE", "Medidor de humedad para materia prima y harina", "Certificaciones y calidad", "certifications_quality", "Rango, método y calibración pendientes de especificación."),
        ("QA-GRANULOMETRY", "Juego de tamices para control granulométrico", "Certificaciones y calidad", "certifications_quality", "Aberturas y método de ensayo pendientes de producto objetivo."),
        ("QA-SAMPLER", "Muestreador de vainas y productos", "Certificaciones y calidad", "certifications_quality", "Diseño de muestreo y representatividad pendientes de protocolo."),
        ("QA-BALANCE", "Balanza de laboratorio", "Certificaciones y calidad", "certifications_quality", "Capacidad, resolución y calibración pendientes de requerimiento."),
        ("QA-FOREIGN", "Kit de inspección de materias extrañas", "Certificaciones y calidad", "certifications_quality", "Método y requerimientos de calidad pendientes de validar."),
        ("QA-LAB", "Equipamiento de laboratorio", "Certificaciones y calidad", "certifications_quality", "Equipamiento definido por plan de calidad y análisis."),
    ]
    return [_machine(*entry) for entry in entries]


def default_plan(total_surface_ha: float = 200) -> dict[str, Any]:
    plan = {
        "version": 1,
        "forest": {
            "total_surface_ha": total_surface_ha,
            "species": "Prosopis spp. (identificación pendiente)",
            "survey_status": "Pendiente de relevamiento de campo",
            "environmental_permits": "Pendientes de determinación según autoridad competente",
            "sectors": [
                {
                    "id": "sector-general",
                    "name": "Sector general (pendiente de subdivisión)",
                    "surface_ha": total_surface_ha,
                    "usable_surface_ha": None,
                    "adult_tree_count": None,
                    "production_per_tree_kg_year": None,
                    "spatial_distribution": "Pendiente de inventario georreferenciado",
                    "species": "Prosopis spp. (identificación pendiente)",
                    "health_status": "Pendiente de evaluación sanitaria",
                    "production_reference_t": 340,
                    "recoverable_pct": 80,
                    "collection_loss_pct": 5,
                    "storage_loss_pct": 2,
                    "accessibility": "Pendiente de relevamiento",
                    "distance_to_plant_km": None,
                    "gps_reference": "",
                }
            ],
        },
        "scenarios": [
            {
                "id": "conservative",
                "name": "Pesimista",
                "annual_production_t": 280,
                "collection_days": 90,
                "hours_per_day": 8,
                "machine_availability_pct": 80,
                "processing_capacity_kg_h": 750,
                "expanded_capacity_kg_h": 1500,
                "process_stage_capacity_kg_h": {stage_id: None for stage_id, _ in PROCESS_STAGES},
                "storage_capacity_t": None,
                "initial_moisture_pct": None,
                "target_moisture_pct": None,
                "industrial_loss_pct": 5,
                "seed_yield_pct": 10,
                "integral_line_pct": 0,
                "pulp_seed_line_pct": 100,
                "integral_flour_yield_pct": 80,
                "pulp_flour_yield_pct": 35,
                "byproduct_recovery_pct": 40,
                "integral_flour_sales_pct": 0,
                "pulp_flour_sales_pct": 0,
                "seeds_sales_pct": 0,
                "byproduct_sales_pct": 0,
                "integral_flour_price_usd_kg": None,
                "pulp_flour_price_usd_kg": None,
                "seeds_price_usd_kg": None,
                "byproduct_price_usd_kg": None,
            },
            {
                "id": "base",
                "name": "Base",
                "annual_production_t": 340,
                "collection_days": 90,
                "hours_per_day": 8,
                "machine_availability_pct": 80,
                "processing_capacity_kg_h": 750,
                "expanded_capacity_kg_h": 1500,
                "process_stage_capacity_kg_h": {stage_id: None for stage_id, _ in PROCESS_STAGES},
                "storage_capacity_t": None,
                "initial_moisture_pct": None,
                "target_moisture_pct": None,
                "industrial_loss_pct": 5,
                "seed_yield_pct": 10,
                "integral_line_pct": 0,
                "pulp_seed_line_pct": 100,
                "integral_flour_yield_pct": 80,
                "pulp_flour_yield_pct": 35,
                "byproduct_recovery_pct": 40,
                "integral_flour_sales_pct": 0,
                "pulp_flour_sales_pct": 0,
                "seeds_sales_pct": 0,
                "byproduct_sales_pct": 0,
                "integral_flour_price_usd_kg": None,
                "pulp_flour_price_usd_kg": None,
                "seeds_price_usd_kg": None,
                "byproduct_price_usd_kg": None,
            },
            {
                "id": "optimistic",
                "name": "Optimista",
                "annual_production_t": 400,
                "collection_days": 90,
                "hours_per_day": 8,
                "machine_availability_pct": 80,
                "processing_capacity_kg_h": 750,
                "expanded_capacity_kg_h": 1500,
                "process_stage_capacity_kg_h": {stage_id: None for stage_id, _ in PROCESS_STAGES},
                "storage_capacity_t": None,
                "initial_moisture_pct": None,
                "target_moisture_pct": None,
                "industrial_loss_pct": 5,
                "seed_yield_pct": 10,
                "integral_line_pct": 0,
                "pulp_seed_line_pct": 100,
                "integral_flour_yield_pct": 80,
                "pulp_flour_yield_pct": 35,
                "byproduct_recovery_pct": 40,
                "integral_flour_sales_pct": 0,
                "pulp_flour_sales_pct": 0,
                "seeds_sales_pct": 0,
                "byproduct_sales_pct": 0,
                "integral_flour_price_usd_kg": None,
                "pulp_flour_price_usd_kg": None,
                "seeds_price_usd_kg": None,
                "byproduct_price_usd_kg": None,
            },
        ],
        "machinery": _default_machinery(),
        "facilities": _default_facilities(),
        "site_services": _default_site_services(),
        "workforce": _default_workforce(),
        "supplier_candidates": [
            {"name": name, "status": "Candidato pendiente de verificación", "notes": "No existe asociación verificada con un equipo específico."}
            for name in ("Dindel", "Prillwitz", "Fabrimac", "Tecno Merced", "Tecnomills", "SAG", "De Blasi", "CEDAR")
        ],
        "budget": [
            {
                "id": area_id,
                "name": label,
                "capex_usd": None,
                "opex_usd_year": None,
                "working_capital_usd": None,
                "executed_usd": 0,
                "expenses": [],
                "status": "Pendiente de estimación",
                "source": "",
                "receipt_url": "",
                "notes": "",
            }
            for area_id, label in BUDGET_AREAS
        ],
        "funding": {
            "unit_price_usd": PARTICIPATION_UNIT_USD,
            "opening_balance_usd": 0,
            "units_issued_simulated": 0,
            "contributions": [],
            "legal_nature": "Pendiente de definición y validación legal; no implica derechos reales ni rentabilidad.",
            "campaign_reference": "",
            "asset_id": "",
        },
    }
    for scenario in plan["scenarios"]:
        scenario["economic_inputs"] = default_cost_model()
    return plan


def _number(value: Any, label: str, minimum: float = 0, maximum: float = 1_000_000_000, nullable: bool = False) -> float | None:
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{label}: ingresá un número válido." if value is not None else f"{label}: valor pendiente no permitido.")
    number = float(value)
    if not minimum <= number <= maximum:
        raise ValueError(f"{label}: el valor debe estar entre {minimum} y {maximum}.")
    return number


def _text(value: Any, label: str, maximum: int = 500, required: bool = False) -> str:
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise ValueError(f"{label}: texto requerido de hasta {maximum} caracteres.")
    return value.strip()


def validate_plan(plan: Any) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise ValueError("El plan de AgroFi debe ser un objeto.")
    normalized = copy.deepcopy(plan)
    forest = normalized.get("forest")
    if not isinstance(forest, dict):
        raise ValueError("Faltan los datos del relevamiento forestal.")
    total_surface = _number(forest.get("total_surface_ha"), "Superficie total", 0.01, 1_000_000)
    forest["total_surface_ha"] = total_surface
    forest["species"] = _text(forest.get("species"), "Especie", 120, True)
    forest["survey_status"] = _text(forest.get("survey_status", ""), "Estado del relevamiento", 180)
    forest["environmental_permits"] = _text(forest.get("environmental_permits", ""), "Autorizaciones ambientales", 300)
    sectors = forest.get("sectors")
    if not isinstance(sectors, list) or not sectors:
        raise ValueError("El relevamiento debe conservar al menos un sector.")
    sector_area = 0.0
    sector_ids: set[str] = set()
    for sector in sectors:
        if not isinstance(sector, dict):
            raise ValueError("Cada sector forestal debe ser un objeto.")
        sector_id = _text(sector.get("id"), "Identificador del sector", 64, True)
        if sector_id in sector_ids:
            raise ValueError("Los identificadores de sectores deben ser únicos.")
        sector_ids.add(sector_id)
        sector["id"] = sector_id
        sector["name"] = _text(sector.get("name"), "Nombre del sector", 120, True)
        sector["surface_ha"] = _number(sector.get("surface_ha"), "Superficie del sector", 0, total_surface)
        usable = _number(sector.get("usable_surface_ha"), "Superficie aprovechable", 0, 1_000_000, nullable=True)
        if usable is not None and usable > sector["surface_ha"]:
            raise ValueError("La superficie aprovechable no puede superar la superficie del sector.")
        sector["usable_surface_ha"] = usable
        trees = _number(sector.get("adult_tree_count"), "Árboles adultos", 0, 100_000_000, nullable=True)
        if trees is not None and not trees.is_integer():
            raise ValueError("La cantidad de árboles adultos debe ser un entero.")
        sector["adult_tree_count"] = int(trees) if trees is not None else None
        sector["production_per_tree_kg_year"] = _number(sector.get("production_per_tree_kg_year"), "Producción por árbol (kg/año)", 0, 100_000, nullable=True)
        sector["production_reference_t"] = _number(sector.get("production_reference_t"), "Producción de referencia del sector", 0, 1_000_000)
        for key, label in (("recoverable_pct", "Fracción recolectable"), ("collection_loss_pct", "Pérdida de recolección"), ("storage_loss_pct", "Pérdida de almacenamiento")):
            sector[key] = _number(sector.get(key), label, 0, 100)
        for key, label, limit in (("spatial_distribution", "Distribución espacial", 500), ("species", "Especie del sector", 120), ("health_status", "Estado sanitario", 180), ("accessibility", "Accesibilidad", 180), ("gps_reference", "Referencia GPS", 300)):
            sector[key] = _text(sector.get(key, ""), label, limit)
        sector["distance_to_plant_km"] = _number(sector.get("distance_to_plant_km"), "Distancia a planta (km)", 0, 100_000, nullable=True)
        sector_area += sector["surface_ha"]
    if sector_area > total_surface + 1e-8:
        raise ValueError("La superficie sumada de los sectores no puede superar la superficie total del proyecto.")

    facilities = normalized.get("facilities")
    if not isinstance(facilities, list) or not facilities:
        raise ValueError("El diseño debe incluir al menos un sector edilicio.")
    facility_ids: set[str] = set()
    for facility in facilities:
        if not isinstance(facility, dict):
            raise ValueError("Cada sector edilicio debe ser un registro individual.")
        facility_id = _text(facility.get("id"), "Identificador edilicio", 64, True)
        if facility_id in facility_ids:
            raise ValueError("Los identificadores edilicios deben ser únicos.")
        facility_ids.add(facility_id)
        facility["id"] = facility_id
        facility["name"] = _text(facility.get("name"), "Sector edilicio", 160, True)
        if facility.get("budget_area") not in {area_id for area_id, _ in BUDGET_AREAS}:
            raise ValueError("Cada sector edilicio debe asociarse a un área presupuestaria válida.")
        for key, label in (("covered_m2", "Superficie cubierta"), ("semi_covered_m2", "Superficie semicubierta"), ("outdoor_m2", "Superficie exterior")):
            facility[key] = _number(facility.get(key), f"{label} (m²)", 0, 10_000_000)
        facility["clear_height_m"] = _number(facility.get("clear_height_m"), "Altura libre (m)", 0, 100, nullable=True)
        facility["storage_capacity_t"] = _number(facility.get("storage_capacity_t"), "Capacidad de almacenamiento (t)", 0, 1_000_000, nullable=True)
        facility["floor_load_kg_m2"] = _number(facility.get("floor_load_kg_m2"), "Carga admisible de piso (kg/m²)", 0, 1_000_000, nullable=True)
        storage_role = facility.get("storage_role", "no aplica")
        if storage_role not in {"no aplica", "raw", "flour", "seeds", "byproducts"}:
            raise ValueError("El uso de almacenamiento debe ser válido.")
        facility["storage_role"] = storage_role
        for key, label, limit in (
            ("floor_type", "Tipo de piso", 240),
            ("ventilation", "Ventilación", 300),
            ("humidity_control", "Control de humedad", 300),
            ("pest_protection", "Control de plagas", 300),
            ("fire_protection", "Protección contra incendios", 300),
            ("storage_system", "Sistema de almacenamiento", 300),
            ("inventory_rotation", "Rotación de inventario", 240),
            ("contamination_control", "Control de contaminación", 300),
            ("handling_equipment", "Movimiento interno", 300),
            ("flow_notes", "Notas de flujo y layout", 500),
        ):
            facility[key] = _text(facility.get(key, ""), label, limit)
        costs = facility.get("costs_usd", {})
        if not isinstance(costs, dict):
            raise ValueError("Los costos de obra de cada sector deben estar desglosados.")
        legacy_costs = {
            key: _number(costs.get(key), f"{facility['name']} · {label} (USD)", 0, 1_000_000_000_000, nullable=True)
            for key, label in FACILITY_COST_FIELDS.items()
        }
        alternatives = facility.get("construction_alternatives")
        if alternatives is None:
            alternatives = [{
                "id": "base",
                "name": "Base",
                "method": "Pendiente de definir",
                "quote_status": "Pendiente de cotización",
                "notes": "",
                "costs_usd": legacy_costs,
            }]
        if not isinstance(alternatives, list) or not alternatives or len(alternatives) > 30:
            raise ValueError("Cada sector debe tener entre 1 y 30 alternativas constructivas.")
        alternative_ids: set[str] = set()
        for alternative in alternatives:
            if not isinstance(alternative, dict):
                raise ValueError("Cada alternativa constructiva debe ser un registro individual.")
            alternative_id = _text(alternative.get("id"), "Identificador de alternativa constructiva", 64, True)
            if alternative_id in alternative_ids:
                raise ValueError("Los identificadores de alternativas constructivas deben ser únicos por sector.")
            alternative_ids.add(alternative_id)
            alternative["id"] = alternative_id
            alternative["name"] = _text(alternative.get("name"), "Nombre de alternativa constructiva", 120, True)
            alternative["method"] = _text(alternative.get("method", ""), "Método constructivo", 240)
            alternative["quote_status"] = _text(alternative.get("quote_status", "Pendiente de cotización"), "Estado de cotización de obra", 80)
            alternative["notes"] = _text(alternative.get("notes", ""), "Notas de alternativa constructiva", 500)
            alternative_costs = alternative.get("costs_usd", {})
            if not isinstance(alternative_costs, dict):
                raise ValueError("Cada alternativa debe tener costos desglosados.")
            alternative["costs_usd"] = {
                key: _number(alternative_costs.get(key), f"{alternative['name']} · {label} (USD)", 0, 1_000_000_000_000, nullable=True)
                for key, label in FACILITY_COST_FIELDS.items()
            }
        active_alternative_id = _text(facility.get("active_construction_alternative_id", alternatives[0]["id"]), "Alternativa constructiva seleccionada", 64, True)
        active_alternative = next((item for item in alternatives if item["id"] == active_alternative_id), None)
        if active_alternative is None:
            raise ValueError("La alternativa constructiva seleccionada no existe en el sector.")
        facility["construction_alternatives"] = alternatives
        facility["active_construction_alternative_id"] = active_alternative_id
        facility["costs_usd"] = copy.deepcopy(active_alternative["costs_usd"])

    site_services = normalized.get("site_services")
    if not isinstance(site_services, list):
        raise ValueError("Los servicios e instalaciones complementarias deben ser una lista.")
    service_ids: set[str] = set()
    for service in site_services:
        if not isinstance(service, dict):
            raise ValueError("Cada servicio industrial debe ser un registro individual.")
        service_id = _text(service.get("id"), "Identificador de servicio", 64, True)
        if service_id in service_ids:
            raise ValueError("Los identificadores de servicios deben ser únicos.")
        service_ids.add(service_id)
        service["id"] = service_id
        for key, label, limit in (
            ("name", "Servicio", 160),
            ("specifications", "Especificación del servicio", 500),
            ("capacity_unit", "Unidad de capacidad", 40),
            ("mode", "Modalidad del servicio", 60),
            ("provider", "Proveedor del servicio", 180),
            ("quote_status", "Estado de cotización del servicio", 80),
            ("notes", "Notas del servicio", 500),
        ):
            service[key] = _text(service.get(key, ""), label, limit, key == "name")
        if service.get("budget_area") not in {area_id for area_id, _ in BUDGET_AREAS}:
            raise ValueError("Cada servicio debe asociarse a un área presupuestaria válida.")
        service["capacity"] = _number(service.get("capacity"), "Capacidad del servicio", 0, 1_000_000_000, nullable=True)
        service["capex_usd"] = _number(service.get("capex_usd"), "CAPEX del servicio", 0, 1_000_000_000_000, nullable=True)
        service["opex_usd_year"] = _number(service.get("opex_usd_year"), "OPEX anual del servicio", 0, 1_000_000_000_000, nullable=True)

    workforce = normalized.get("workforce")
    if not isinstance(workforce, list):
        raise ValueError("La dotación de personal debe ser una lista.")
    role_ids: set[str] = set()
    for role in workforce:
        if not isinstance(role, dict):
            raise ValueError("Cada puesto debe ser un registro individual.")
        role_id = _text(role.get("id"), "Identificador de puesto", 64, True)
        if role_id in role_ids:
            raise ValueError("Los identificadores de puestos deben ser únicos.")
        role_ids.add(role_id)
        role["id"] = role_id
        role["role"] = _text(role.get("role"), "Puesto", 160, True)
        role["employment_type"] = _text(role.get("employment_type", "Permanente"), "Tipo de contratación", 40, True)
        if role["employment_type"] not in {"Permanente", "Estacional"}:
            raise ValueError("El tipo de contratación debe ser Permanente o Estacional.")
        quantity = _number(role.get("quantity"), "Cantidad de personas", 0, 100_000, nullable=True)
        if quantity is not None and not quantity.is_integer():
            raise ValueError("La cantidad de personas debe ser un número entero.")
        role["quantity"] = int(quantity) if quantity is not None else None
        role["hours_per_week"] = _number(role.get("hours_per_week", 40), "Jornada semanal (horas)", 0, 168)
        role["monthly_salary_usd"] = _number(role.get("monthly_salary_usd"), "Remuneración mensual (USD)", 0, 1_000_000_000, nullable=True)
        role["social_charges_pct"] = _number(role.get("social_charges_pct"), "Cargas sociales (%)", 0, 300, nullable=True)
        months = _number(role.get("months_per_year"), "Meses trabajados por año", 0, 12)
        if not months.is_integer():
            raise ValueError("Los meses trabajados por año deben ser un número entero.")
        role["months_per_year"] = int(months)
        role["source"] = _text(role.get("source", ""), "Fuente de costos laborales", 240)

    suppliers = normalized.get("supplier_candidates", [])
    if not isinstance(suppliers, list):
        raise ValueError("Los candidatos a proveedores deben ser una lista.")
    supplier_names: set[str] = set()
    for supplier in suppliers:
        if not isinstance(supplier, dict):
            raise ValueError("Cada candidato a proveedor debe ser un registro individual.")
        supplier["name"] = _text(supplier.get("name"), "Proveedor candidato", 180, True)
        if supplier["name"].casefold() in supplier_names:
            raise ValueError("Los proveedores candidatos deben ser únicos.")
        supplier_names.add(supplier["name"].casefold())
        supplier["status"] = _text(supplier.get("status", "Pendiente de verificación"), "Estado del proveedor", 100)
        supplier["notes"] = _text(supplier.get("notes", ""), "Notas del proveedor", 500)

    scenarios = normalized.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("El proyecto debe tener al menos un escenario de producción.")
    scenario_ids: set[str] = set()
    scenario_names: set[str] = set()
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            raise ValueError("Cada escenario debe ser un objeto.")
        scenario_id = _text(scenario.get("id"), "Identificador del escenario", 64, True)
        name = _text(scenario.get("name"), "Nombre del escenario", 100, True)
        if scenario_id in scenario_ids or name.casefold() in scenario_names:
            raise ValueError("Los escenarios deben tener identificadores y nombres únicos.")
        scenario_ids.add(scenario_id)
        scenario_names.add(name.casefold())
        scenario["id"] = scenario_id
        scenario["name"] = name
        ranges = {
            "annual_production_t": (0, 1_000_000),
            "collection_days": (1, 365),
            "hours_per_day": (0.1, 24),
            "machine_availability_pct": (0, 100),
            "processing_capacity_kg_h": (0, 1_000_000),
            "expanded_capacity_kg_h": (0, 1_000_000),
            "storage_capacity_t": (0, 1_000_000),
            "initial_moisture_pct": (0, 100),
            "target_moisture_pct": (0, 100),
            "industrial_loss_pct": (0, 100),
            "seed_yield_pct": (0, 100),
            "integral_line_pct": (0, 100),
            "pulp_seed_line_pct": (0, 100),
            "integral_flour_yield_pct": (0, 100),
            "pulp_flour_yield_pct": (0, 100),
            "byproduct_recovery_pct": (0, 100),
            "integral_flour_sales_pct": (0, 100),
            "pulp_flour_sales_pct": (0, 100),
            "seeds_sales_pct": (0, 100),
            "byproduct_sales_pct": (0, 100),
        }
        for key, (minimum, maximum) in ranges.items():
            nullable = key in {"storage_capacity_t", "initial_moisture_pct", "target_moisture_pct"}
            scenario[key] = _number(scenario.get(key), key, minimum, maximum, nullable)
        stage_capacities = scenario.get("process_stage_capacity_kg_h", {})
        if not isinstance(stage_capacities, dict):
            raise ValueError("Las capacidades por etapa deben ser un objeto.")
        unknown_stages = set(stage_capacities) - {stage_id for stage_id, _ in PROCESS_STAGES}
        if unknown_stages:
            raise ValueError("Hay capacidades asignadas a etapas de proceso desconocidas.")
        scenario["process_stage_capacity_kg_h"] = {
            stage_id: _number(stage_capacities.get(stage_id), f"Capacidad de {stage_name} (kg/h)", 0, 1_000_000, nullable=True)
            for stage_id, stage_name in PROCESS_STAGES
        }
        scenario["economic_inputs"] = validate_cost_model(scenario.get("economic_inputs"))
        if not math.isclose(scenario["integral_line_pct"] + scenario["pulp_seed_line_pct"], 100, abs_tol=1e-8):
            raise ValueError("La asignación de materia prima entre harina integral y línea pulpa/semillas debe sumar 100%.")
        if (scenario["initial_moisture_pct"] is None) != (scenario["target_moisture_pct"] is None):
            raise ValueError("Completá la humedad inicial y final juntas, o dejá ambas pendientes.")
        if scenario["initial_moisture_pct"] is not None and scenario["target_moisture_pct"] >= 100:
            raise ValueError("La humedad objetivo debe ser menor que 100% para conservar materia seca procesable.")
        if scenario["initial_moisture_pct"] is not None and scenario["target_moisture_pct"] > scenario["initial_moisture_pct"]:
            raise ValueError("La humedad objetivo no puede superar la humedad inicial.")
        for key in ("integral_flour_price_usd_kg", "pulp_flour_price_usd_kg", "seeds_price_usd_kg", "byproduct_price_usd_kg"):
            scenario[key] = _number(scenario.get(key), key, 0, 1_000_000, nullable=True)

    machinery = normalized.get("machinery")
    if not isinstance(machinery, list):
        raise ValueError("El inventario de maquinaria debe ser una lista.")
    machine_ids: set[str] = set()
    for machine in machinery:
        if not isinstance(machine, dict):
            raise ValueError("Cada máquina debe ser un objeto individual.")
        machine_id = _text(machine.get("id"), "Identificador de máquina", 64, True)
        if machine_id in machine_ids:
            raise ValueError("Los identificadores de maquinaria deben ser únicos.")
        machine_ids.add(machine_id)
        for key, label, limit in (("code", "Código", 40), ("name", "Máquina", 140), ("category", "Categoría", 100), ("stage", "Etapa", 100), ("function", "Función", 500), ("specifications", "Especificaciones", 500), ("dimensions", "Dimensiones", 180), ("construction_material", "Material de construcción", 180), ("installation_requirements", "Requisitos de instalación", 400), ("complementary_equipment", "Equipos complementarios", 300), ("power_supply", "Alimentación requerida", 120), ("provider", "Proveedor", 180), ("country", "País de origen", 100), ("commercial_url", "Enlace comercial", 500), ("quote_status", "Estado de cotización", 80), ("acquisition_mode", "Modalidad", 40), ("status", "Estado", 40), ("process_stage", "Etapa de proceso", 40), ("include_in_capacity", "Incluir en capacidad", 5), ("include_in_collection_capacity", "Incluir capacidad de recolección", 5), ("facility_id", "Sector de instalación", 64)):
            machine[key] = _text(machine.get(key, ""), label, limit, key in {"code", "name", "stage"})
        if machine["process_stage"] and machine["process_stage"] not in {stage_id for stage_id, _ in PROCESS_STAGES}:
            raise ValueError("La etapa de proceso de una máquina no es válida.")
        if machine["include_in_capacity"] not in {"Sí", "No"}:
            raise ValueError("La inclusión en la capacidad de proceso debe ser Sí o No.")
        if machine["include_in_collection_capacity"] not in {"Sí", "No"}:
            raise ValueError("La inclusión en la capacidad de recolección debe ser Sí o No.")
        if machine["facility_id"] and machine["facility_id"] not in facility_ids:
            raise ValueError("La máquina debe referenciar un sector edilicio existente.")
        machine["quantity"] = _number(machine.get("quantity"), "Cantidad de equipos", 0, 10_000)
        if not machine["quantity"].is_integer():
            raise ValueError("La cantidad de equipos debe ser un número entero.")
        machine["quantity"] = int(machine["quantity"])
        if machine.get("budget_area") not in {area_id for area_id, _ in BUDGET_AREAS}:
            raise ValueError("La maquinaria debe asociarse a un área presupuestaria válida.")
        for key in ("capacity_kg_h", "capacity_kg_ha_day", "installation_area_m2", "weight_kg", "energy_kwh_t", "power_kw", "fuel_l_h", "unit_price_usd", "transport_usd", "import_usd", "installation_usd", "commissioning_usd", "annual_maintenance_usd", "annual_lease_usd", "service_usd_per_t", "useful_life_years"):
            machine[key] = _number(machine.get(key), key, 0, 1_000_000_000, nullable=True)
        if machine["include_in_capacity"] == "Sí" and (not machine["process_stage"] or not machine["capacity_kg_h"]):
            raise ValueError("Para sumar una máquina a la capacidad indicá etapa de proceso y capacidad nominal mayor que cero.")
        if machine["include_in_collection_capacity"] == "Sí" and (machine["budget_area"] != "harvesting_machinery" or not machine["capacity_kg_h"] or not machine["quantity"]):
            raise ValueError("Para sumar una recolectora a la capacidad ingresá cantidad, capacidad kg/h y el área de recolección.")
        operators = _number(machine.get("operators_required"), "Operarios requeridos", 0, 10_000, nullable=True)
        if operators is not None and not operators.is_integer():
            raise ValueError("La cantidad de operarios requeridos debe ser un entero.")
        machine["operators_required"] = int(operators) if operators is not None else None
        machine["actual_paid_usd"] = _number(machine.get("actual_paid_usd", 0), "Gasto ejecutado del equipo", 0, 1_000_000_000)
        quotes = machine.get("quotes", [])
        if not isinstance(quotes, list):
            raise ValueError("Las cotizaciones deben ser una lista.")
        for quote in quotes:
            if not isinstance(quote, dict):
                raise ValueError("Cada cotización debe ser un objeto.")
            quote["id"] = _text(quote.get("id"), "Identificador de cotización", 64, True)
            quote["provider"] = _text(quote.get("provider"), "Proveedor de cotización", 180, True)
            quote["country"] = _text(quote.get("country", ""), "País de origen", 100)
            quote["url"] = _text(quote.get("url", ""), "Enlace de cotización", 500)
            quote["status"] = _text(quote.get("status", "Cotizado"), "Estado de cotización", 80)
            quote["acquisition_mode"] = _text(quote.get("acquisition_mode", "Compra"), "Modalidad de adquisición", 40)
            for key, label, limit in (
                ("dimensions", "Dimensiones de cotización", 180),
                ("construction_material", "Material de cotización", 180),
                ("installation_requirements", "Requisitos de instalación de cotización", 400),
                ("complementary_equipment", "Equipos complementarios cotizados", 300),
                ("power_supply", "Alimentación de cotización", 120),
            ):
                quote[key] = _text(quote.get(key, ""), label, limit)
            quote["price_usd"] = _number(quote.get("price_usd"), "Precio cotizado en USD", 0, 1_000_000_000, nullable=True)
            for key in ("transport_usd", "import_usd", "installation_usd", "commissioning_usd", "annual_maintenance_usd", "annual_lease_usd", "service_usd_per_t", "capacity_kg_h", "capacity_kg_ha_day", "installation_area_m2", "weight_kg", "energy_kwh_t", "power_kw", "fuel_l_h", "useful_life_years"):
                quote[key] = _number(quote.get(key), key, 0, 1_000_000_000, nullable=True)
            operators = _number(quote.get("operators_required"), "Operarios requeridos", 0, 10_000, nullable=True)
            if operators is not None and not operators.is_integer():
                raise ValueError("La cantidad de operarios requeridos debe ser un entero.")
            quote["operators_required"] = int(operators) if operators is not None else None
            if not any(quote[key] is not None for key in ("price_usd", "annual_lease_usd", "service_usd_per_t")):
                raise ValueError("La cotización debe incluir precio de compra, alquiler anual o costo de servicio por tonelada.")
            required_quote_field = {"compra": "price_usd", "alquiler": "annual_lease_usd", "servicio contratado": "service_usd_per_t"}.get(quote["acquisition_mode"].casefold())
            if required_quote_field and quote[required_quote_field] is None:
                raise ValueError("La cotización debe incluir el importe de la modalidad seleccionada.")
            quote["date"] = _text(quote.get("date", ""), "Fecha de cotización", 40)
            quote["notes"] = _text(quote.get("notes", ""), "Notas de cotización", 500)

    budget = normalized.get("budget")
    if not isinstance(budget, list) or not budget:
        raise ValueError("El presupuesto debe contener áreas discriminadas.")
    budget_ids: set[str] = set()
    for row in budget:
        if not isinstance(row, dict):
            raise ValueError("Cada partida presupuestaria debe ser un objeto.")
        row_id = _text(row.get("id"), "Área presupuestaria", 80, True)
        if row_id in budget_ids:
            raise ValueError("Las áreas presupuestarias deben ser únicas.")
        budget_ids.add(row_id)
        row["name"] = _text(row.get("name"), "Nombre del área", 140, True)
        for key in ("capex_usd", "opex_usd_year", "working_capital_usd"):
            row[key] = _number(row.get(key), key, 0, 1_000_000_000_000, nullable=True)
        row["executed_usd"] = _number(row.get("executed_usd", 0), "Gasto ejecutado", 0, 1_000_000_000_000)
        expenses = row.get("expenses", [])
        if not isinstance(expenses, list):
            raise ValueError("El detalle de gastos debe ser una lista.")
        expense_ids: set[str] = set()
        for expense in expenses:
            if not isinstance(expense, dict):
                raise ValueError("Cada gasto ejecutado debe ser un registro individual.")
            expense_id = _text(expense.get("id"), "Identificador del gasto", 64, True)
            if expense_id in expense_ids:
                raise ValueError("Los identificadores de gastos deben ser únicos dentro de cada área.")
            expense_ids.add(expense_id)
            expense["id"] = expense_id
            expense["description"] = _text(expense.get("description"), "Descripción del gasto", 180, True)
            expense["amount_usd"] = _number(expense.get("amount_usd"), "Importe del gasto", 0.01, 1_000_000_000_000)
            expense["date"] = _text(expense.get("date", ""), "Fecha del gasto", 40)
            expense["receipt_url"] = _text(expense.get("receipt_url", ""), "Comprobante del gasto", 500)
            expense["reference"] = _text(expense.get("reference", ""), "Referencia del gasto", 180)
        for key, label, limit in (("status", "Estado presupuestario", 80), ("source", "Fuente del importe", 240), ("receipt_url", "Enlace de comprobante", 500), ("notes", "Notas presupuestarias", 1000)):
            row[key] = _text(row.get(key, ""), label, limit)

    funding = normalized.get("funding")
    if not isinstance(funding, dict):
        raise ValueError("Faltan los datos de financiación participativa.")
    funding["unit_price_usd"] = _number(funding.get("unit_price_usd", PARTICIPATION_UNIT_USD), "Precio por unidad", 0.01, 1_000_000)
    funding["opening_balance_usd"] = _number(funding.get("opening_balance_usd", 0), "Fondos previos/importados", 0, 1_000_000_000_000)
    issued = _number(funding.get("units_issued_simulated", 0), "Unidades simuladas emitidas", 0, 1_000_000_000)
    if not issued.is_integer():
        raise ValueError("Las unidades emitidas deben ser un número entero.")
    funding["units_issued_simulated"] = int(issued)
    contributions = funding.get("contributions", [])
    if not isinstance(contributions, list):
        raise ValueError("El registro de aportes debe ser una lista.")
    contribution_ids: set[str] = set()
    for contribution in contributions:
        if not isinstance(contribution, dict):
            raise ValueError("Cada aporte debe ser un registro individual.")
        contribution_id = _text(contribution.get("id"), "Identificador del aporte", 64, True)
        if contribution_id in contribution_ids:
            raise ValueError("Los identificadores de aportes deben ser únicos.")
        contribution_ids.add(contribution_id)
        contribution["id"] = contribution_id
        contribution["participant_ref"] = _text(contribution.get("participant_ref", ""), "Referencia del participante", 120)
        units = _number(contribution.get("units"), "Unidades del aporte", 1, 1_000_000_000)
        if not units.is_integer():
            raise ValueError("Cada aporte debe ser de una o más unidades enteras.")
        contribution["units"] = int(units)
        contribution["unit_price_usd"] = _number(contribution.get("unit_price_usd", funding["unit_price_usd"]), "Precio unitario del aporte", 0.01, 1_000_000)
        status = _text(contribution.get("status", "Comprometido"), "Estado del aporte", 30)
        if status not in {"Comprometido", "Recibido", "Cancelado"}:
            raise ValueError("El estado del aporte debe ser Comprometido, Recibido o Cancelado.")
        contribution["status"] = status
        contribution["date"] = _text(contribution.get("date", ""), "Fecha del aporte", 40)
        contribution["reference"] = _text(contribution.get("reference", ""), "Referencia de operación", 180)
    for key, label, limit in (("legal_nature", "Naturaleza de las unidades", 1000), ("campaign_reference", "Referencia de campaña", 200), ("asset_id", "Identificador de activo", 200)):
        funding[key] = _text(funding.get(key, ""), label, limit)
    return normalized


def calculate_scenario(plan: dict[str, Any], scenario_id: str) -> dict[str, Any]:
    """Calculate resource, process, budget and fundraising without external data."""
    p = validate_plan(plan)
    scenario = next((item for item in p["scenarios"] if item["id"] == scenario_id), None)
    if scenario is None:
        raise KeyError("No se encontró el escenario productivo.")
    forest = p["forest"]
    sectors = forest["sectors"]
    reference_total = sum(item["production_reference_t"] for item in sectors)
    gross_t = scenario["annual_production_t"]
    if gross_t > 0 and reference_total <= 0:
        raise ValueError("Asigná producción de referencia a uno o más sectores para distribuir la producción anual.")
    recoverable_t = 0.0
    collection_losses_t = 0.0
    harvested_t = 0.0
    collected_t = 0.0
    storage_losses_t = 0.0
    sector_results = []
    for sector in sectors:
        share = sector["production_reference_t"] / reference_total if reference_total > 0 else 0
        sector_gross = gross_t * share
        before_loss = sector_gross * sector["recoverable_pct"] / 100
        collection_loss = before_loss * sector["collection_loss_pct"] / 100
        after_collection = before_loss - collection_loss
        storage_loss = after_collection * sector["storage_loss_pct"] / 100
        sector_collected = after_collection - storage_loss
        recoverable_t += before_loss
        collection_losses_t += collection_loss
        harvested_t += after_collection
        storage_losses_t += storage_loss
        collected_t += sector_collected
        tree_count = sector["adult_tree_count"]
        sector_results.append({
            "sector_id": sector["id"],
            "name": sector["name"],
            "surface_ha": sector["surface_ha"],
            "usable_surface_ha": sector["usable_surface_ha"],
            "adult_tree_count": tree_count,
            "density_trees_per_ha": tree_count / sector["surface_ha"] if tree_count is not None and sector["surface_ha"] else None,
            "production_per_tree_kg_year": sector["production_per_tree_kg_year"],
            "tree_based_production_t": tree_count * sector["production_per_tree_kg_year"] / 1000 if tree_count is not None and sector["production_per_tree_kg_year"] is not None else None,
            "gross_t": sector_gross,
            "recoverable_t": before_loss,
            "collection_losses_t": collection_loss,
            "harvested_t": after_collection,
            "storage_losses_t": storage_loss,
            "collected_t": sector_collected,
            "transported_t": sector_collected,
            "plant_inlet_t": sector_collected,
            "distance_to_plant_km": sector["distance_to_plant_km"],
            "transport_t_km": sector_collected * sector["distance_to_plant_km"] if sector["distance_to_plant_km"] is not None else None,
        })

    days = scenario["collection_days"]
    hours = scenario["hours_per_day"]
    annual_hours = days * hours
    collection_daily_t = collected_t / days
    collection_required_kg_h = collected_t * 1000 / annual_hours
    known_collection_capacity = sum(
        machine["capacity_kg_h"] * machine["quantity"]
        for machine in p["machinery"]
        if machine["include_in_collection_capacity"] == "Sí"
    )

    dry_mass_fraction = 1.0
    if scenario["initial_moisture_pct"] is not None:
        dry_mass_fraction = (1 - scenario["initial_moisture_pct"] / 100) / (1 - scenario["target_moisture_pct"] / 100)
    post_loss_fraction = dry_mass_fraction * (1 - scenario["industrial_loss_pct"] / 100)
    integral_share = scenario["integral_line_pct"] / 100
    pulp_share = scenario["pulp_seed_line_pct"] / 100
    integral_output_fraction = scenario["integral_flour_yield_pct"] / 100
    seed_output_fraction = scenario["seed_yield_pct"] / 100
    pulp_output_fraction = scenario["pulp_flour_yield_pct"] / 100
    byproduct_fraction = scenario["byproduct_recovery_pct"] / 100
    final_product_fraction = post_loss_fraction * (
        integral_share * (integral_output_fraction + (1 - integral_output_fraction) * byproduct_fraction)
        + pulp_share * (
            seed_output_fraction
            + (1 - seed_output_fraction) * (pulp_output_fraction + (1 - pulp_output_fraction) * byproduct_fraction)
        )
    )
    stage_feed_fractions = {
        "receiving": 1.0,
        "cleaning": 1.0,
        "drying": 1.0,
        "breaking": dry_mass_fraction,
        "separation": post_loss_fraction,
        "milling": post_loss_fraction,
        "classification": post_loss_fraction,
        "refining": post_loss_fraction,
        "packaging": final_product_fraction,
    }

    def stage_capacity_summary(line_capacity_kg_h: float) -> tuple[float, list[dict[str, Any]]]:
        limits: list[float] = []
        rows: list[dict[str, Any]] = []
        for stage_id, stage_name in PROCESS_STAGES:
            selected = [
                machine for machine in p["machinery"]
                if machine["include_in_capacity"] == "Sí"
                and machine["process_stage"] == stage_id
                and machine["quantity"] > 0
            ]
            if selected:
                capacity_kg_h = min(machine["capacity_kg_h"] * machine["quantity"] for machine in selected)
                source = "Cuello de botella entre equipos seleccionados"
            else:
                override = scenario["process_stage_capacity_kg_h"][stage_id]
                capacity_kg_h = override if override is not None else line_capacity_kg_h
                source = "Capacidad por etapa" if override is not None else "Capacidad general de línea"
            stage_nominal_t = capacity_kg_h * annual_hours / 1000
            stage_effective_t = stage_nominal_t * scenario["machine_availability_pct"] / 100
            feed_fraction = stage_feed_fractions[stage_id]
            raw_equivalent_limit_t = stage_effective_t / feed_fraction if feed_fraction > 0 else None
            if raw_equivalent_limit_t is not None:
                limits.append(raw_equivalent_limit_t)
            rows.append({
                "id": stage_id,
                "name": stage_name,
                "capacity_kg_h": capacity_kg_h,
                "nominal_capacity_t": stage_nominal_t,
                "effective_capacity_t": stage_effective_t,
                "feed_fraction_of_raw": feed_fraction,
                "raw_equivalent_capacity_t": raw_equivalent_limit_t,
                "source": source,
                "included_equipment": [machine["name"] for machine in selected],
            })
        return (min(limits) if limits else 0.0), rows

    nominal_capacity_t = scenario["processing_capacity_kg_h"] * annual_hours / 1000
    effective_capacity_t, process_stage_rows = stage_capacity_summary(scenario["processing_capacity_kg_h"])
    raw_for_process_t = min(collected_t, effective_capacity_t)
    unprocessed_t = max(0.0, collected_t - raw_for_process_t)
    raw_storage_capacity = sum(
        facility["storage_capacity_t"] or 0
        for facility in p["facilities"]
        if facility["storage_role"] == "raw"
    )
    storage_limit = scenario["storage_capacity_t"] if scenario["storage_capacity_t"] is not None else raw_storage_capacity
    storage_shortfall_t = max(0.0, unprocessed_t - storage_limit) if storage_limit is not None else None

    moisture_removed_t = 0.0
    dried_t = raw_for_process_t
    if scenario["initial_moisture_pct"] is not None:
        initial = scenario["initial_moisture_pct"] / 100
        target = scenario["target_moisture_pct"] / 100
        dried_t = raw_for_process_t * (1 - initial) / (1 - target) if target < 1 else raw_for_process_t
        moisture_removed_t = raw_for_process_t - dried_t
    industrial_loss_t = dried_t * scenario["industrial_loss_pct"] / 100
    output_mass_t = dried_t - industrial_loss_t
    integral_feed_t = output_mass_t * scenario["integral_line_pct"] / 100
    pulp_seed_feed_t = output_mass_t * scenario["pulp_seed_line_pct"] / 100
    integral_flour_t = integral_feed_t * scenario["integral_flour_yield_pct"] / 100
    integral_residual_t = integral_feed_t - integral_flour_t
    seeds_t = pulp_seed_feed_t * scenario["seed_yield_pct"] / 100
    pulp_after_seeds_t = pulp_seed_feed_t - seeds_t
    pulp_flour_t = pulp_after_seeds_t * scenario["pulp_flour_yield_pct"] / 100
    pulp_residual_t = pulp_after_seeds_t - pulp_flour_t
    flour_t = integral_flour_t + pulp_flour_t
    residual_t = integral_residual_t + pulp_residual_t
    byproducts_t = residual_t * scenario["byproduct_recovery_pct"] / 100
    residues_t = residual_t - byproducts_t
    mass_balance_t = moisture_removed_t + industrial_loss_t + seeds_t + flour_t + byproducts_t + residues_t

    capacity_limited_stages = [
        row["name"] for row in process_stage_rows
        if row["raw_equivalent_capacity_t"] is not None
        and row["raw_equivalent_capacity_t"] < collected_t
        and math.isclose(row["raw_equivalent_capacity_t"], effective_capacity_t, rel_tol=1e-8, abs_tol=1e-8)
    ]
    for row in process_stage_rows:
        factor = row["feed_fraction_of_raw"]
        row["actual_feed_t"] = raw_for_process_t * factor
        row["capacity_utilization_pct"] = row["actual_feed_t"] / row["effective_capacity_t"] * 100 if row["effective_capacity_t"] else None

    flour_storage_capacity = sum(
        facility["storage_capacity_t"] or 0
        for facility in p["facilities"]
        if facility["storage_role"] == "flour"
    )
    seeds_storage_capacity = sum(
        facility["storage_capacity_t"] or 0
        for facility in p["facilities"]
        if facility["storage_role"] == "seeds"
    )
    byproduct_storage_capacity = sum(
        facility["storage_capacity_t"] or 0
        for facility in p["facilities"]
        if facility["storage_role"] == "byproducts"
    )
    storage_products = {
        "raw": {"capacity_t": storage_limit, "required_t": unprocessed_t, "shortfall_t": storage_shortfall_t},
        "flour": {"capacity_t": flour_storage_capacity, "required_t": flour_t, "shortfall_t": max(0.0, flour_t - flour_storage_capacity)},
        "seeds": {"capacity_t": seeds_storage_capacity, "required_t": seeds_t, "shortfall_t": max(0.0, seeds_t - seeds_storage_capacity)},
        "byproducts": {"capacity_t": byproduct_storage_capacity, "required_t": byproducts_t, "shortfall_t": max(0.0, byproducts_t - byproduct_storage_capacity)},
    }

    budget_by_area = {row["id"]: {"id": row["id"], "name": row["name"], "capex_usd": row["capex_usd"] or 0, "opex_usd_year": row["opex_usd_year"] or 0, "working_capital_usd": row["working_capital_usd"] or 0, "executed_usd": row["executed_usd"] + sum(expense["amount_usd"] for expense in row["expenses"]), "status": row["status"], "source": row["source"], "receipt_url": row["receipt_url"], "expenses": row["expenses"]} for row in p["budget"]}
    facility_rows = []
    facility_capex = 0.0
    unpriced_facility_count = 0

    def machine_selected_for_layout(machine: dict[str, Any]) -> bool:
        return (
            machine["include_in_capacity"] == "Sí"
            or machine["include_in_collection_capacity"] == "Sí"
            or machine["status"].casefold() == "seleccionado"
            or machine["acquisition_mode"].casefold() in {"compra", "alquiler", "servicio contratado"}
        )

    for facility in p["facilities"]:
        costs = facility["costs_usd"]
        known_costs = {key: value for key, value in costs.items() if value is not None}
        total_cost = sum(known_costs.values())
        if len(known_costs) != len(FACILITY_COST_FIELDS):
            unpriced_facility_count += 1
        facility_capex += total_cost
        if facility["budget_area"] in budget_by_area:
            budget_by_area[facility["budget_area"]]["capex_usd"] += total_cost
        equipment_area = sum(
            (machine["installation_area_m2"] or 0) * machine["quantity"]
            for machine in p["machinery"]
            if machine["facility_id"] == facility["id"] and machine_selected_for_layout(machine)
        )
        unknown_equipment_area_count = sum(
            1 for machine in p["machinery"]
            if machine["facility_id"] == facility["id"] and machine["quantity"] > 0 and machine_selected_for_layout(machine) and machine["installation_area_m2"] is None
        )
        available_floor_area = facility["covered_m2"] + facility["semi_covered_m2"]
        facility_rows.append({
            "id": facility["id"],
            "name": facility["name"],
            "budget_area": facility["budget_area"],
            "covered_m2": facility["covered_m2"],
            "semi_covered_m2": facility["semi_covered_m2"],
            "outdoor_m2": facility["outdoor_m2"],
            "clear_height_m": facility["clear_height_m"],
            "storage_capacity_t": facility["storage_capacity_t"],
            "storage_role": facility["storage_role"],
            "equipment_area_required_m2": equipment_area,
            "equipment_area_unknown_count": unknown_equipment_area_count,
            "equipment_area_gap_m2": max(0.0, equipment_area - available_floor_area),
            "costs_usd": costs,
            "known_cost_usd": total_cost,
            "cost_completeness": "incompleto" if len(known_costs) != len(FACILITY_COST_FIELDS) else "cargado",
        })

    site_service_rows = []
    site_services_capex = 0.0
    site_services_opex = 0.0
    unpriced_service_count = 0
    for service in p["site_services"]:
        service_capex = service["capex_usd"] or 0
        service_opex = service["opex_usd_year"] or 0
        if service["capex_usd"] is None or service["opex_usd_year"] is None:
            unpriced_service_count += 1
        site_services_capex += service_capex
        site_services_opex += service_opex
        if service["budget_area"] in budget_by_area:
            budget_by_area[service["budget_area"]]["capex_usd"] += service_capex
            budget_by_area[service["budget_area"]]["opex_usd_year"] += service_opex
        site_service_rows.append({**service, "capex_usd": service_capex, "opex_usd_year": service_opex})

    workforce_rows = []
    payroll_opex = 0.0
    unpriced_workforce_count = 0
    for role in p["workforce"]:
        quantity = role["quantity"]
        cost_complete = (
            quantity is not None
            and role["monthly_salary_usd"] is not None
            and role["social_charges_pct"] is not None
        )
        annual_cost = (
            quantity * role["monthly_salary_usd"] * role["months_per_year"] * (1 + role["social_charges_pct"] / 100)
            if cost_complete else None
        )
        if not cost_complete:
            unpriced_workforce_count += 1
        elif annual_cost is not None:
            payroll_opex += annual_cost
        workforce_rows.append({**role, "annual_cost_usd": annual_cost, "cost_complete": cost_complete})

    budget_capex = sum(row["capex_usd"] or 0 for row in p["budget"]) + facility_capex + site_services_capex
    budget_opex = sum(row["opex_usd_year"] or 0 for row in p["budget"]) + payroll_opex + site_services_opex
    working_capital = sum(row["working_capital_usd"] or 0 for row in p["budget"])
    budget_by_area["labor"]["opex_usd_year"] += payroll_opex
    machine_capex = 0.0
    machine_opex = 0.0
    unpriced = 0
    machine_rows = []
    for machine in p["machinery"]:
        qty = machine["quantity"]
        mode = machine["acquisition_mode"].casefold()
        if qty and mode in ("compra", "buy"):
            if machine["unit_price_usd"] is None:
                unpriced += 1
                capex = 0.0
            else:
                capex = qty * (machine["unit_price_usd"] + sum(machine[key] or 0 for key in ("transport_usd", "import_usd", "installation_usd", "commissioning_usd")))
            machine_capex += capex
            machine_opex += qty * (machine["annual_maintenance_usd"] or 0)
        elif qty and mode in ("alquiler", "lease"):
            if machine["annual_lease_usd"] is None:
                unpriced += 1
            machine_opex += qty * (machine["annual_lease_usd"] or 0)
        elif qty and mode in ("servicio", "servicio contratado", "service"):
            if machine["service_usd_per_t"] is None:
                unpriced += 1
            machine_opex += qty * (machine["service_usd_per_t"] or 0) * collected_t
        elif qty:
            unpriced += 1
        if machine["budget_area"] in budget_by_area:
            target = budget_by_area[machine["budget_area"]]
            if mode in ("compra", "buy"):
                target["capex_usd"] += capex
                target["opex_usd_year"] += qty * (machine["annual_maintenance_usd"] or 0)
            elif mode in ("alquiler", "lease"):
                target["opex_usd_year"] += qty * (machine["annual_lease_usd"] or 0)
            elif mode in ("servicio", "servicio contratado", "service"):
                target["opex_usd_year"] += qty * (machine["service_usd_per_t"] or 0) * collected_t
            target["executed_usd"] += machine["actual_paid_usd"]
        machine_rows.append({"id": machine["id"], "name": machine["name"], "quantity": qty, "mode": machine["acquisition_mode"], "status": machine["status"], "capex_usd": capex if qty and mode in ("compra", "buy") else 0, "actual_paid_usd": machine["actual_paid_usd"]})

    capex = budget_capex + machine_capex
    opex = budget_opex + machine_opex
    objective = capex + opex + working_capital
    unit_price = p["funding"]["unit_price_usd"]
    units_needed = math.ceil(objective / unit_price) if objective > 0 else 0
    received_contributions = [item for item in p["funding"]["contributions"] if item["status"] == "Recibido"]
    committed_contributions = [item for item in p["funding"]["contributions"] if item["status"] == "Comprometido"]
    contribution_raised = sum(item["units"] * item["unit_price_usd"] for item in received_contributions)
    raised = p["funding"]["opening_balance_usd"] + contribution_raised
    units_issued = p["funding"]["units_issued_simulated"]
    spending = sum(area["executed_usd"] for area in budget_by_area.values())
    revenue_by_product = {}
    unpriced_products = []
    for product, tonnes, price_key, sales_key in (
        ("integral_flour", integral_flour_t, "integral_flour_price_usd_kg", "integral_flour_sales_pct"),
        ("pulp_flour", pulp_flour_t, "pulp_flour_price_usd_kg", "pulp_flour_sales_pct"),
        ("seeds", seeds_t, "seeds_price_usd_kg", "seeds_sales_pct"),
        ("byproducts", byproducts_t, "byproduct_price_usd_kg", "byproduct_sales_pct"),
    ):
        price = scenario[price_key]
        sold_t = tonnes * scenario[sales_key] / 100
        revenue = sold_t * 1000 * price if price is not None else None
        if price is None and sold_t > 0:
            unpriced_products.append(product)
        revenue_by_product[product] = {"produced_t": tonnes, "sold_t": sold_t, "price_usd_kg": price, "revenue_usd": revenue}
    known_revenues = [item["revenue_usd"] for item in revenue_by_product.values() if item["revenue_usd"] is not None]
    known_revenue = sum(known_revenues) if known_revenues else 0.0
    total_revenue = None if unpriced_products else known_revenue
    operating_result = total_revenue - opex if total_revenue is not None else None
    parametric_capex = facility_capex + site_services_capex
    parametric_capex_complete = unpriced_facility_count == 0 and all(
        service["capex_usd"] is not None for service in p["site_services"]
    )
    parametric_opex = site_services_opex
    parametric_opex_complete = all(
        service["opex_usd_year"] is not None for service in p["site_services"]
    )
    for machine in p["machinery"]:
        quantity = machine["quantity"]
        if not quantity or not machine_selected_for_layout(machine):
            continue
        mode = machine["acquisition_mode"].casefold()
        if mode in {"compra", "buy"}:
            purchase_costs = ("unit_price_usd", "transport_usd", "import_usd", "installation_usd", "commissioning_usd")
            if any(machine[key] is None for key in purchase_costs):
                parametric_capex_complete = False
            parametric_capex += quantity * sum(machine[key] or 0 for key in purchase_costs)
            if machine["annual_maintenance_usd"] is None:
                parametric_opex_complete = False
            else:
                parametric_opex += quantity * machine["annual_maintenance_usd"]
        elif mode in {"alquiler", "lease"}:
            if machine["annual_lease_usd"] is None:
                parametric_opex_complete = False
            else:
                parametric_opex += quantity * machine["annual_lease_usd"]
        elif mode in {"servicio", "servicio contratado", "service"}:
            if machine["service_usd_per_t"] is None:
                parametric_opex_complete = False
            else:
                parametric_opex += quantity * machine["service_usd_per_t"] * collected_t
        else:
            parametric_capex_complete = False
            parametric_opex_complete = False
    sold_kg = sum(item["sold_t"] for item in revenue_by_product.values()) * 1000
    parametric_finance = calculate_parametric_budget(
        scenario["economic_inputs"],
        {
            "collected_t": collected_t,
            "processed_t": raw_for_process_t,
            "flour_t": flour_t,
            "seeds_t": seeds_t,
            "sold_kg": sold_kg,
            "revenue_usd_year": total_revenue,
            "revenue_complete": total_revenue is not None,
            "collection_days": scenario["collection_days"],
        },
        participation_unit_usd=p["funding"]["unit_price_usd"],
        shared_capex_usd=parametric_capex,
        shared_capex_complete=parametric_capex_complete,
        shared_opex_usd_year=parametric_opex,
        shared_opex_complete=parametric_opex_complete,
    )
    bottlenecks = []
    if known_collection_capacity == 0:
        bottlenecks.append("capacidad de recolección pendiente de especificación/cotización")
    elif known_collection_capacity < collection_required_kg_h:
        bottlenecks.append("recolección")
    if effective_capacity_t < collected_t:
        bottlenecks.append("procesamiento industrial")
        bottlenecks.extend(f"etapa limitante: {stage}" for stage in capacity_limited_stages)
    if storage_shortfall_t is not None and storage_shortfall_t > 0:
        bottlenecks.append("almacenamiento")
    area_totals = []
    for area in budget_by_area.values():
        total = area["capex_usd"] + area["opex_usd_year"] + area["working_capital_usd"]
        area_totals.append({**area, "total_usd": total, "funded_pct": area["executed_usd"] / total * 100 if total else None, "share_pct": total / objective * 100 if objective else None})
    budget_unknown_count = sum(1 for row in p["budget"] if row["capex_usd"] is None or row["opex_usd_year"] is None or row["working_capital_usd"] is None)
    covered_area_m2 = sum(facility["covered_m2"] for facility in p["facilities"])
    semi_covered_area_m2 = sum(facility["semi_covered_m2"] for facility in p["facilities"])
    outdoor_area_m2 = sum(facility["outdoor_m2"] for facility in p["facilities"])
    facility_area_gap_count = sum(1 for facility in facility_rows if facility["equipment_area_gap_m2"] > 0)
    equipment_area_unknown_count = sum(facility["equipment_area_unknown_count"] for facility in facility_rows)
    used_surface = sum(sector["usable_surface_ha"] for sector in sectors) if all(sector["usable_surface_ha"] is not None for sector in sectors) else None
    known_tree_count = sum(sector["adult_tree_count"] for sector in sectors) if all(sector["adult_tree_count"] is not None for sector in sectors) else None

    return {
        "scenario": {"id": scenario["id"], "name": scenario["name"]},
        "forest": {
            "total_surface_ha": forest["total_surface_ha"],
            "usable_surface_ha": used_surface,
            "adult_tree_count": known_tree_count,
            "species": forest["species"],
            "survey_status": forest["survey_status"],
            "sector_count": len(sectors),
            "sectors": sector_results,
            "production_reference_t": gross_t,
            "biological_potential_t": gross_t,
            "recoverable_t": recoverable_t,
            "production_available_t": recoverable_t,
            "collection_losses_t": collection_losses_t,
            "harvested_t": harvested_t,
            "collected_t": collected_t,
            "transported_t": collected_t,
            "plant_inlet_t": collected_t,
            "storage_losses_t": storage_losses_t,
            "daily_collection_t": collection_daily_t,
            "collection_required_kg_h": collection_required_kg_h,
            "collection_capacity_known_kg_h": known_collection_capacity,
        },
        "industrial": {
            "process_flow": [
                "Vainas recolectadas en bosque natural",
                "Descarga, pesaje, inspección y recepción",
                "Limpieza preliminar y separación de cuerpos extraños",
                "Secado y acondicionamiento según humedad medida",
                "Quebrado regulable",
                "Separación de pulpa, semillas y fracciones",
                "Rutas diferenciadas de molienda integral y pulpa/semillas",
                "Clasificación y refinamiento",
                "Control de calidad, envasado, almacenamiento y expedición",
            ],
            "campaign_hours": annual_hours,
            "nominal_capacity_t": nominal_capacity_t,
            "effective_capacity_t": effective_capacity_t,
            "effective_capacity_daily_t": effective_capacity_t / days if days else None,
            "plant_utilization_pct": raw_for_process_t / effective_capacity_t * 100 if effective_capacity_t else None,
            "required_capacity_kg_h": collected_t * 1000 / (annual_hours * scenario["machine_availability_pct"] / 100) if annual_hours and scenario["machine_availability_pct"] else None,
            "configured_line_capacity_kg_h": scenario["processing_capacity_kg_h"],
            "expanded_capacity_t": stage_capacity_summary(scenario["expanded_capacity_kg_h"])[0],
            "process_stages": process_stage_rows,
            "capacity_bottlenecks": capacity_limited_stages,
            "processed_t": raw_for_process_t,
            "unprocessed_t": unprocessed_t,
            "storage_capacity_t": storage_limit,
            "storage_shortfall_t": storage_shortfall_t,
            "product_storage": storage_products,
            "moisture_removed_t": moisture_removed_t,
            "industrial_losses_t": industrial_loss_t,
            "output_mass_t": output_mass_t,
            "flour_t": flour_t,
            "integral_flour_t": integral_flour_t,
            "pulp_flour_t": pulp_flour_t,
            "integral_flour_line_feed_t": integral_feed_t,
            "pulp_seed_line_feed_t": pulp_seed_feed_t,
            "seeds_t": seeds_t,
            "byproducts_t": byproducts_t,
            "residues_t": residues_t,
            "mass_balance_t": mass_balance_t,
            "mass_balance_difference_t": raw_for_process_t - mass_balance_t,
            "bottlenecks": bottlenecks,
            "expansion_capacity_t": stage_capacity_summary(scenario["expanded_capacity_kg_h"])[0],
        },
        "commercial": {
            "products": revenue_by_product,
            "known_revenue_usd": known_revenue,
            "total_revenue_usd": total_revenue,
            "unpriced_products": unpriced_products,
        },
        "parametric_finance": parametric_finance,
        "budget": {
            "capex_usd": capex,
            "budget_capex_usd": budget_capex,
            "machinery_capex_usd": machine_capex,
            "facility_capex_usd": facility_capex,
            "site_services_capex_usd": site_services_capex,
            "opex_usd_year": opex,
            "payroll_opex_usd_year": payroll_opex,
            "site_services_opex_usd_year": site_services_opex,
            "working_capital_usd": working_capital,
            "total_funding_target_usd": objective,
            "cost_per_kg_collected_usd": opex / (collected_t * 1000) if collected_t else None,
            "cost_per_covered_m2_usd": facility_capex / covered_area_m2 if covered_area_m2 else None,
            "cost_per_built_m2_usd": facility_capex / (covered_area_m2 + semi_covered_area_m2) if covered_area_m2 + semi_covered_area_m2 else None,
            "investment_per_usable_ha_usd": capex / used_surface if used_surface else None,
            "operating_result_usd_year": operating_result,
            "budget_areas": area_totals,
            "machinery": machine_rows,
            "facilities": facility_rows,
            "site_services": site_service_rows,
            "workforce": workforce_rows,
            "facility_area_m2": {
                "covered": covered_area_m2,
                "semi_covered": semi_covered_area_m2,
                "outdoor": outdoor_area_m2,
                "all_floor": covered_area_m2 + semi_covered_area_m2,
            },
            "supplier_candidates": p["supplier_candidates"],
            "unpriced_machinery_count": unpriced,
            "unpriced_facility_count": unpriced_facility_count,
            "unpriced_service_count": unpriced_service_count,
            "unpriced_workforce_count": unpriced_workforce_count,
            "equipment_area_gap_count": facility_area_gap_count,
            "equipment_area_unknown_count": equipment_area_unknown_count,
            "unestimated_budget_area_count": budget_unknown_count,
            "completeness": "incompleto" if unpriced or unpriced_facility_count or unpriced_service_count or unpriced_workforce_count or budget_unknown_count or unpriced_products else "completo con los datos ingresados",
        },
        "funding": {
            "unit_price_usd": unit_price,
            "units_needed": units_needed,
            "raised_usd": raised,
            "opening_balance_usd": p["funding"]["opening_balance_usd"],
            "contribution_raised_usd": contribution_raised,
            "funded_pct": raised / objective * 100 if objective else 0,
            "units_issued_simulated": units_issued,
            "contribution_units_received": sum(item["units"] for item in received_contributions),
            "contribution_units_committed": sum(item["units"] for item in committed_contributions),
            "remaining_units": max(0, units_needed - units_issued),
            "spent_usd": spending,
            "available_balance_usd": raised - spending,
            "campaign_reference": p["funding"]["campaign_reference"],
            "asset_id": p["funding"]["asset_id"],
            "parametric_target_usd": parametric_finance["funding_target_usd"],
            "parametric_units_needed": parametric_finance["funding_units_needed"],
            "status": "simulación local; no es una campaña ni emisión on-chain",
        },
        "assumptions": [
            "El bosque es natural y preexistente: no se incluyen plantines, plantación, viveros ni riego de implantación.",
            "La especie exacta, árboles adultos, superficie aprovechable y distribución espacial siguen pendientes de relevamiento; no se supone densidad uniforme.",
            "El volumen transportado y el que ingresa a planta igualan el recolectado neto porque aún no hay una tasa medida de pérdida de transporte; no se infieren pérdidas adicionales.",
            "Los escenarios 280/340/400 t son referencias editables de simulación, no mediciones certificadas.",
            "Porcentajes de recuperación y pérdidas, disponibilidad de planta y rendimientos industriales son supuestos configurables.",
            "La capacidad nominal de planta se calcula con kg/h × horas/día × días × disponibilidad; la ampliación es un escenario alternativo, no equipo adquirido.",
            "Los sectores cubiertos/semicubiertos/exteriores y las capacidades de almacenamiento son una distribución preliminar editable de 680 m²; requieren layout, ingeniería, habilitación y cotizaciones para ser ejecutables.",
            "La capacidad total en serie la limita la etapa con menor capacidad equivalente de materia prima; equipos candidatos solo participan cuando se marcan para el diseño y sus capacidades verificadas se ingresan.",
            "El costo de personal solo se suma cuando cantidad, remuneración y cargas sociales están informadas; faltantes no se interpretan como costo cero.",
            "La humedad no se estima si no se cargan ambas mediciones; el agua removida se separa de las pérdidas industriales para balancear masa.",
            "Precios, costos y cotizaciones vacíos no equivalen a costo cero: el objetivo de financiación refleja solo importes cargados y se marca incompleto.",
            "Las unidades de USD 5 y fondos recaudados son una simulación local configurable; no crean derechos, tokens, campaña ni transacción Cardano.",
        ],
    }
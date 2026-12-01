"""What the block "Strukturgleichungsmodell" shows (surveys/_sem.html), gathered for the template: the tables of
app/sem/tables.py, the diagram, the versions and the lavaan syntax of one estimate. The template reads them from one
View (`sv`) and builds the markup; it calls no part of the model itself. Each value is computed when the template first
asks for it and once only, so a part the page leaves out costs nothing."""
from functools import cached_property

from app.sem import diagram as sem_diagram
from app.sem import model as sem_model
from app.sem import r_script as sem_r_script
from app.sem import tables as sem_tables
from app.sem import versions as sem_versions


class View:
    HTMT_MAX, REL_MAX, VIF_MAX = sem_tables.HTMT_MAX, sem_tables.REL_MAX, sem_tables.VIF_MAX

    def __init__(self, survey, sem, sem_boot=None):
        self.survey, self.sem = survey, sem
        self.boot = (sem_boot or {}).get("result")  # the bootstrap of this estimate, once drawn
        self.fit = sem.get("fit") or {}
        self.structural = sem.get("mode") != "measurement"

    @cached_property
    def method_name(self):
        return sem_model.methods()[self.sem.get("method")]

    @cached_property
    def versions(self):
        """The versions of the model (app/sem/versions.py); none for a failed or a weighted estimate."""
        if self.fit and not self.sem.get("error") and not self.sem.get("weighted"):
            return sem_versions.page(self.survey)
        return None

    @cached_property
    def error_text(self):
        return sem_tables.error_text(self.sem)

    @cached_property
    def marks(self):
        return sem_tables.fit_marks(self.fit)

    @cached_property
    def residuals(self):
        return sem_tables.residual_table(self.sem)

    @cached_property
    def _measurement(self):
        return sem_tables.measurement_table(self.sem)

    @property
    def measurement(self):
        return self._measurement[0]

    @property
    def htmt(self):
        return self._measurement[1]

    @cached_property
    def weak(self):
        return sem_tables.weak_measurement(self.measurement)

    @cached_property
    def steps(self):
        return sem_tables.step_checks(self.sem, self.boot) if self.structural else None

    @cached_property
    def dropped(self):
        """{code: reason} of the items the study plan leaves out of the model."""
        from app import study_plan

        return study_plan.plan_of(self.survey)["sem"].get("dropped")

    @cached_property
    def htmt_upper(self):
        return sem_tables.htmt_interval(self.sem, self.boot)

    @cached_property
    def htmt_mixed(self):
        return sem_tables.htmt_mixed(self.sem)

    @cached_property
    def formative(self):
        return sem_tables.formative_table(self.sem, self.boot)

    @cached_property
    def formative_words(self):
        return sem_tables.formative_words()

    @cached_property
    def redundancy(self):
        return sem_tables.redundancy_table(self.sem, self.boot)

    @cached_property
    def redundancy_missing(self):
        return sem_tables.redundancy_missing(self.sem)

    @cached_property
    def diagram(self):
        return sem_diagram.diagram(self.sem, self.boot)

    @cached_property
    def drag_data(self):
        return sem_diagram.drag_data(self.diagram)

    @cached_property
    def paths(self):
        return sem_tables.path_table(self.sem, self.boot)

    @cached_property
    def r2(self):
        return sem_tables.r2_table(self.sem)

    @cached_property
    def moderation(self):
        return sem_tables.moderation_table(self.sem, self.boot)

    @cached_property
    def indirect(self):
        return sem_tables.indirect_table(self.sem, self.boot)

    @cached_property
    def totals(self):
        return sem_tables.total_table(self.sem, self.boot) if self.structural else []

    @cached_property
    def trace(self):
        return sem_tables.trace_view(self.sem, self.boot)

    @cached_property
    def syntax(self):
        return sem_r_script.lavaan_syntax(self.survey) if self.structural else None

    @cached_property
    def prediction(self):
        return sem_tables.predict_table(self.sem)

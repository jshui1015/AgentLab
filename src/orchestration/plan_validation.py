"""Combine independent planning errors without accepting an invalid plan."""

from contextlib import contextmanager


class PlanValidationError(ValueError):
    def __init__(self, errors):
        self.errors = tuple(dict.fromkeys(errors))
        message = self.errors[0] if len(self.errors) == 1 else "\n".join(
            f"{index}. {error}" for index, error in enumerate(self.errors, 1)
        )
        super().__init__(message)


@contextmanager
def collect_validation_errors(errors):
    try:
        yield
    except PlanValidationError as error:
        errors.extend(error.errors)
    except ValueError as error:
        errors.append(str(error))


def raise_validation_errors(errors):
    if errors:
        raise PlanValidationError(errors)

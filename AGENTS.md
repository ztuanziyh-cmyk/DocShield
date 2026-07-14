DocShield Coding Rules

Code Style

* Write concise, direct, readable code.
* Use a natural student-project style.
* Prefer simple functions and small classes.
* Avoid enterprise-style architecture and boilerplate.
* Avoid unnecessary abstraction, inheritance, factories, managers, services, adapters, and wrappers.
* Do not create extra files or classes unless they clearly simplify the current task.
* Prefer modifying existing code over broad refactoring.
* Implement only the requested functionality.
* Do not add speculative features for future use.
* Use clear but not excessively long variable and function names.
* Keep comments short and only explain non-obvious logic.
* Do not write long AI-style comments or docstrings.
* Prefer explicit code over clever or overly compressed code.
* Use existing dependencies when possible. Do not add a dependency for a small task that can be implemented directly.

Code Size

* Choose the smallest correct implementation.
* Keep normal functions reasonably short.
* Do not split simple logic across many files.
* Do not create one trivial class or function per file.
* Do not rewrite working code merely to make it look more professional.
* Avoid duplicate validation and duplicate helper functions.

Python

* Use Python 3.11.
* Add type hints to important functions, but do not overuse complex generic types.
* Prefer plain functions for parsing, geometry, normalization, matching, and scoring.
* Use classes only when state or a stable interface is genuinely needed.
* Prefer pathlib.Path for file paths.
* Avoid global mutable state.
* Do not catch broad exceptions unless handling an application boundary.

Local Tests

Important functional modules should contain a small self-test at the bottom of the same file:

def _self_test() -> None:
    # Use a few small deterministic examples.
    assert ...
    print("self-test passed")
if __name__ == "__main__":
    _self_test()

Self-tests should:

* use plain assert;
* remain short;
* test the main case and one edge case;
* not run when the module is imported;
* not require network access;
* not depend on user-specific absolute paths;
* use temporary directories when files are needed.

Do not insert test statements inside production function bodies.

Larger integration tests may be placed under tests/ only when necessary.

Working Rules

Before writing code:

1. Read the existing related files.
2. Reuse existing logic where reasonable.
3. Change the minimum number of files.
4. Do not add unrelated infrastructure.

After writing code:

1. Run the local self-test.
2. Run directly related tests when they exist.
3. State which files changed and which tests passed.

The goal is small, correct, understandable code that one student can fully maintain.
# validate

Declarative field-level validation annotations (`@validate::*`), struct-level cross-field validation (`Validate`), and RFC 7807 Problem Details JSON serialization for Agni.

Use `validate` to validate request DTOs, configuration structs, CLI inputs, or domain models with zero HTTP framework coupling.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add validate
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
validate = "0.3.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
validate = { path = "../agni-packages/packages/validate" }
```

## Quick Start

```agni
module main;

import std::string::String;
import validate;

struct SignupRequest impl validate::Validate {
    @validate::NonBlank
    @validate::TrimmedLength { min: 2, max: 32 }
    pub username: String;

    @validate::Email
    pub email: String;

    @validate::OneOf { values: "free|pro|enterprise" }
    pub plan: String;

    @validate::Range { min: 18, max: 120 }
    pub age: i64;

    @validate::Positive
    @validate::Range { min: 1, max: 65535 }
    pub port: u16? = null;
}

pub fn SignupRequest.validate_struct(self: &Self, out: &mut validate::ValidationErrors) {
    if (self.plan == "enterprise" && self.age < 21) {
        out.push("plan", "enterprise accounts require age >= 21");
    }
}

fn main(): i32 {
    let req = SignupRequest {
        username: String.from("alice"),
        email: String.from("alice@example.com"),
        plan: String.from("pro"),
        age: 30,
        port: 8080,
    };

    // Runs @validate::* field annotations AND Validate.validate_struct
    let errs = validate::validate(&req);
    if (!errs.is_empty()) {
        let problem_json = errs.to_problem_json();
        discard problem_json;
        return 1;
    }

    // For structs that do not implement Validate, run field rules only:
    let field_errs = validate::validate_fields(&req);
    return if (field_errs.is_empty()) { 0 } else { 1 };
}
```

> Optional fields (`String?`, `i64?`, `u16?`, `f64?`, etc.) are validated only when non-null.

## API Quick Reference

### Field Annotations (`@validate::*`)

| Annotation | Supported Field Types | Rule |
|---|---|---|
| `@validate::Length { min, max }` | `String`, `StringView`, optional | Inclusive Unicode scalar count `[min, max]` |
| `@validate::TrimmedLength { min, max }` | `String`, `StringView`, optional | Inclusive Unicode scalar count after trimming whitespace |
| `@validate::NonBlank` | `String`, `StringView`, optional | Rejects empty or whitespace-only strings |
| `@validate::OneOf { values }` | `String`, `StringView`, optional | Exact match against pipe-separated (`\|`) candidates |
| `@validate::Email` | `String`, `StringView`, optional | Pragmatic syntactic email validation |
| `@validate::Positive` | Signed/unsigned ints, `f32`/`f64`, optional | Strictly `> 0` (rejects `0`, negatives, `NaN`, `Inf`) |
| `@validate::Range { min, max }` | Signed/unsigned ints, optional | Inclusive integer bounds `[min, max]` (`i64`) |
| `@validate::FloatRange { min, max }` | `f32`, `f64`, optional | Finite inclusive bounds `[min, max]` (`f64`) |

Checking or building a call to `validate_fields` or `validate` checks the declared field
types even for absent optionals. Use `Range` for integers and `FloatRange`
for floats. Reversed bounds and incompatible annotations fail specialization
with `E0835`. An unused declaration alone need not instantiate validation.
To run the positive and negative check and build probes from this directory, run
`python tests/check_rules.py --agni agni`.

Binders can validate initialized values individually. For example,
`Email.check(value, field, &mut errors)` accepts a string view. A `Range`
value has `check_signed` and `check_unsigned` methods. These append the
same issues as `validate_fields` without requiring a complete record.

`NonBlank` and `TrimmedLength` both use Unicode whitespace. A non-breaking
space or em space on its own now fails `NonBlank`. A zero-width space
(U+200B) still counts as content. Both checks leave the input unchanged.

`OneOf.segments()` borrows each choice as written. In `low| high||urgent`
the second value starts with a space and the third is empty. A wholly empty
declaration has no choices and rejects every string.

### Scope and issue counts

`validate_fields` checks the annotated fields of the supplied record once.
It does not descend into nested records or collections. Each built-in rule
can add at most one issue per field, with a fixed message. A longer input
can take longer to check without adding more issues for that rule.

`validate` then invokes the record's hook once, even when a field failed.
A hook that validates children must bound its own traversal and the number
and size of messages it adds. Prefer a short summary for a collection.
The public `items` list accepts arbitrary entries and has no automatic
truncation. Avoid copying input values into diagnostic messages.

### Core Types & Functions

| Symbol | Purpose |
|---|---|
| `validate::validate_fields<T>(v: &T): ValidationErrors` | Evaluates all `@validate::*` field annotations on `T: meta::Record` |
| `validate::validate<T>(v: &T): ValidationErrors` | Runs `validate_fields` followed by `T.validate_struct` |
| `validate::Validate` | Interface with `fn validate_struct(self: &Self, out: &mut ValidationErrors)` |
| `validate::ValidationErrors` | Error accumulator: `.new()`, `.is_empty()`, `.len()`, `.push(field, msg)`, `.has_field(field)`, `.to_problem_json()` |
| `validate::ValidationIssue` | Single failure (`field: String`, `message: String`) |

## License

MIT — see [LICENSE](LICENSE).

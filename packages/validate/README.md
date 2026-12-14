# validate

Declarative field-level validation annotations (`@validate::*`), struct-level cross-field validation (`Validate`), and RFC 7807 Problem Details JSON serialization for Clynx.

Use `validate` to validate request DTOs, configuration structs, CLI inputs, or domain models with zero HTTP framework coupling.

## Installation

Add `validate` to your `clynx.toml`:

```toml
[dependencies]
validate = "0.1.0"
```

Or reference a local checkout:

```toml
[dependencies]
validate = { path = "../clynx-packages/packages/validate" }
```

## Quick Start

```clynx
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

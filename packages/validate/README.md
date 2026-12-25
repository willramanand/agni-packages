# validate

Declarative field-level validation annotations (`@validate::*`), cross-field `Validate` hooks, and RFC 7807 Problem Details JSON serialization for Agni.

## Install

```sh
agni add validate
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
validate = "0.10.2"
```

## Quickstart

Matches [examples/quickstart.agni](examples/quickstart.agni):

```agni
module main;

import std::io;
import std::string::String;
import validate;

struct SignupRequest: validate::Validate {
    @validate::NonBlank
    @validate::TrimmedLength { min: 2, max: 32 }
    pub username: String;

    @validate::Email
    pub email: String;

    @validate::OneOf { values: "free|pro|enterprise" }
    pub plan: String;

    @validate::Range { min: 18, max: 120 }
    pub age: i64;
}

/// Checks cross-field signup constraints.
pub fn SignupRequest.validate_struct(out: &mut validate::ValidationErrors) {
    if (self.plan == "enterprise" && self.age < 21) {
        out.push("plan", "enterprise accounts require age >= 21");
    }
}

fn main(): i32 {
    let req = SignupRequest {
        username: String::from("alice"),
        email: String::from("alice@example.com"),
        plan: String::from("pro"),
        age: 30,
    };
    let errs = validate::validate(&req);
    if (!errs.is_empty()) {
        discard io::eprintln(errs.to_problem_json().view());
        return 1;
    }
    return 0;
}
```

Optional fields (`String?`, `i64?`, `u16?`, `f64?`, etc.) are checked only when non-null.

## Features

| Annotation | Field Types | Check |
|---|---|---|
| `@validate::Length { min, max }` | `String`, `StringView`, optional | Inclusive Unicode scalar count `[min, max]` |
| `@validate::TrimmedLength { min, max }` | `String`, `StringView`, optional | Inclusive scalar count after Unicode whitespace trim |
| `@validate::NonBlank` | `String`, `StringView`, optional | Rejects empty or Unicode whitespace-only strings |
| `@validate::OneOf { values }` | `String`, `StringView`, optional | Exact match against `\|`-separated segments (empty rejects all) |
| `@validate::Email` | `String`, `StringView`, optional | Syntactic email format check |
| `@validate::Positive` | ints, `f32`/`f64`, optional | Strictly `> 0` (rejects `0`, negatives, `NaN`, `Inf`) |
| `@validate::Range { min, max }` | signed/unsigned ints, optional | Inclusive integer bounds `[min, max]` |
| `@validate::FloatRange { min, max }` | `f32`, `f64`, optional | Finite inclusive bounds `[min, max]` |

- Use `validate::validate_fields(&v)` to run field annotations only, or `validate::validate(&v)` to run field annotations followed by `Validate::validate_struct`.
- Individual rule checkers (`Email::check`, `Range::check_signed`, `Range::check_unsigned`, `OneOf::segments`, etc.) can validate standalone values.
- Incompatible field types or reversed bounds fail specialization with `E0835`.
- Run positive and negative rule checks with `python tests/check_rules.py --agni agni`.

## Common Patterns

- `ValidationErrors`: `.new()`, `.is_empty()`, `.len()`, `.push(field, msg)`, `.has_field(field)`, `.to_problem_json()`.
- `validate_fields` inspects top-level annotated fields once; it does not recurse into nested structs or collections.

## Scope & Caller Responsibilities

`validate` checks declarative field syntax and bounds only. `@Email` is syntactic and does not verify domain existence, deliverability, or ownership; `validate_fields` does not traverse nested records or collections; and `ValidationErrors.items` does not truncate custom entries. Callers are responsible for authorization and business invariants, bounding traversal and message size in `validate_struct` hooks, avoiding echoing raw user input into diagnostic messages, and checking any format/protocol rules outside these annotations.

## License

MIT — see [LICENSE](LICENSE).

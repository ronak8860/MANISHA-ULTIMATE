//! Small Rust policy-observation library.
//! Diagnostic mirror only; Python ToolRegistry remains the final enforcement authority.

use std::ffi::CStr;
use std::os::raw::c_char;

const ABI_VERSION: u32 = 1;

#[no_mangle]
pub extern "C" fn manisha_rust_policy_abi_version() -> u32 {
    ABI_VERSION
}

/// Returns 1 for a protected action name and 0 otherwise.
/// Null pointers, invalid UTF-8 and overlong names are protected (fail closed).
#[no_mangle]
pub unsafe extern "C" fn manisha_rust_is_protected_action(action: *const c_char) -> u8 {
    if action.is_null() {
        return 1;
    }
    let raw = CStr::from_ptr(action);
    if raw.to_bytes().len() > 256 {
        return 1;
    }
    let value = match raw.to_str() {
        Ok(value) => value.to_ascii_lowercase(),
        Err(_) => return 1,
    };
    let protected_terms = [
        "payment", "checkout", "purchase", "transfer", "password",
        "credential", "api_key", "secret", "otp", "cvv", "bank",
        "wallet", "card", "pin", "token", "auth",
    ];
    // Match complete identifier segments; "banking.dashboard" is not a bank transfer.
    // Keep compound identifiers intact (for example api_key), while also
    // checking underscore-separated words (for example bank_transfer).
    let segments: Vec<&str> = value
        .split(|character: char| !(character.is_ascii_alphanumeric() || character == '_'))
        .collect();
    let words: Vec<&str> = value
        .split(|character: char| !character.is_ascii_alphanumeric())
        .collect();
    let protected_compounds = ["api_key", "bank_transfer", "money_transfer"];
    if protected_terms.iter().any(|term| segments.contains(term))
        || protected_compounds.iter().any(|term| segments.contains(term))
        || protected_terms.iter().any(|term| words.contains(term))
    {
        1
    } else {
        0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reports_stable_abi_version() {
        assert_eq!(manisha_rust_policy_abi_version(), 1);
    }

    #[test]
    fn classifies_protected_and_ordinary_actions() {
        let protected = std::ffi::CString::new("browser.checkout.submit").unwrap();
        let ordinary = std::ffi::CString::new("excel.read_range").unwrap();
        unsafe {
            assert_eq!(manisha_rust_is_protected_action(protected.as_ptr()), 1);
            assert_eq!(manisha_rust_is_protected_action(ordinary.as_ptr()), 0);
            assert_eq!(manisha_rust_is_protected_action(std::ptr::null()), 1);
        }
    }

    #[test]
    fn matches_protected_segments_without_blocking_substrings() {
        let bank_transfer = std::ffi::CString::new("bank_transfer.create").unwrap();
        let banking_dashboard = std::ffi::CString::new("banking.dashboard").unwrap();
        let wallet = std::ffi::CString::new("wallet.send").unwrap();
        unsafe {
            assert_eq!(manisha_rust_is_protected_action(bank_transfer.as_ptr()), 1);
            assert_eq!(manisha_rust_is_protected_action(wallet.as_ptr()), 1);
            assert_eq!(manisha_rust_is_protected_action(banking_dashboard.as_ptr()), 0);
        }
    }

    #[test]
    fn rejects_overlong_names() {
        let value = format!("ordinary.{}", "x".repeat(300));
        let action = std::ffi::CString::new(value).unwrap();
        unsafe { assert_eq!(manisha_rust_is_protected_action(action.as_ptr()), 1); }
    }
}

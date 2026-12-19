## MODIFIED Requirements

### Requirement: Default account probe model selection
Account probes without an explicit model MUST use the same ordered registry selection as Images: `gpt-6-luna`, then `gpt-5.6-luna`, then `gpt-5.5`, requiring nonempty plan visibility and no suppression, with `gpt-6-luna` as fallback. Explicit probe models MUST remain unchanged.

#### Scenario: Preferred host is visible
- **WHEN** every candidate has registry plan visibility without suppression
- **THEN** the internal model is `gpt-6-luna`

#### Scenario: Cold registry uses the newest bootstrap host
- **WHEN** the registry uses the bootstrap catalog, which does not list `gpt-6-luna`
- **THEN** the internal model is `gpt-5.6-luna`

#### Scenario: Preferred models unavailable in registry
- **WHEN** only `gpt-5.5` has registry plan visibility without suppression
- **THEN** the internal model is `gpt-5.5`

#### Scenario: No candidate qualifies
- **WHEN** no candidate has plan visibility without suppression
- **THEN** the selected host is `gpt-6-luna` and existing downstream error handling applies

import Foundation

/// Compile-time feature flags for personal vs. public open-source builds.
/// Pass `-DPUBLIC_EDITION` (via `build_app.sh --public`) for public v1.0 releases.
public enum CadenceEdition {
    #if PUBLIC_EDITION
    public static let isPublic: Bool = true
    #else
    public static let isPublic: Bool = false
    #endif

    public static let showEquilibrium: Bool = !isPublic
    public static let showBiometrics: Bool = !isPublic
    public static let showRemoteWeb: Bool = true
    public static let showCadenceFit: Bool = true
    public static let showWhoop: Bool = !isPublic
}

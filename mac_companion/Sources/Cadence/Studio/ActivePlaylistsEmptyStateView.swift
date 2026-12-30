import SwiftUI

public struct ActivePlaylistsEmptyStateView: View {
    public let error: String?
    public let onRetry: () -> Void

    public init(error: String? = nil, onRetry: @escaping () -> Void = {}) {
        self.error = error
        self.onRetry = onRetry
    }

    public var body: some View {
        Group {
            if let error = error {
                VStack(spacing: 8) {
                    Spacer()
                    Image(systemName: "exclamationmark.triangle")
                        .font(.cadenceSystem(size: 32))
                        .foregroundColor(.orange)
                    Text("Failed to load active playlists")
                        .font(.headline)
                        .foregroundColor(.cadenceSecondaryText)
                    Text(error)
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.8))
                    Button("Retry", action: onRetry)
                        .buttonStyle(.bordered)
                        .controlSize(.regular)
                    Spacer()
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                VStack(spacing: 8) {
                    Spacer()
                    Image(systemName: "music.note.house")
                        .font(.cadenceSystem(size: 32))
                        .foregroundColor(.secondary.opacity(0.3))
                    Text("No active AI playlists found on your server.")
                        .font(.headline)
                        .foregroundColor(.cadenceSecondaryText)
                    Text("Playlists generated with Continuum AI DJ will appear here with full metadata and track archives.")
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.8))
                    Spacer()
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
    }
}

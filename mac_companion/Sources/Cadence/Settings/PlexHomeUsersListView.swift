import SwiftUI

/// Renders the list of discovered Plex Home user profiles with PIN authentication and switching.
struct PlexHomeUsersListView: View {
    @ObservedObject var state: AppStateManager
    @Binding var userPins: [String: String]
    let onReloadSettings: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Divider().opacity(0.4)
            HStack {
                Text("Active Plex Profile:")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                Image(systemName: "person.crop.circle.fill")
                    .foregroundColor(state.currentTheme.actionTint)
                Text(state.currentUserName)
                    .font(.cadenceSystem(size: 12, weight: .bold))
                Spacer()
            }

            ForEach(state.homeUsers) { u in
                HStack(spacing: 10) {
                    Image(systemName: u.admin ? "crown.fill" : "person.fill")
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(u.admin ? .orange : .secondary)
                    Text(u.title)
                        .font(.cadenceSystem(size: 12, weight: .semibold))
                    if u.admin {
                        Text("ADMIN")
                            .font(.cadenceSystem(size: 8, weight: .bold))
                            .padding(.horizontal, 4)
                            .padding(.vertical, 1)
                            .background(Color.orange.opacity(0.18))
                            .foregroundColor(.orange)
                            .cornerRadius(4)
                    }
                    Spacer()
                    if u.id == state.currentUserUuid || u.title == state.currentUserName {
                        Text("Active")
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.green)
                    } else {
                        if u.protected {
                            SecureField("PIN", text: Binding(
                                get: { userPins[u.id] ?? "" },
                                set: { userPins[u.id] = $0 }
                            ))
                            .frame(width: 60)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                        }
                        Button("Switch") {
                            let pinToPass = userPins[u.id]
                            state.switchUser(uuid: u.id, pin: pinToPass) { success, _ in
                                if success { onReloadSettings() }
                            }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(state.isSwitchingUser)
                    }
                }
                .padding(.vertical, 1)
            }
        }
    }
}

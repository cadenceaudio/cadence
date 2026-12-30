import SwiftUI

/// Step 3 of the Onboarding Wizard: Configures biometric recovery and workout sync platforms.
public struct FirstRunWearablesStepView: View {
    @ObservedObject var state: AppStateManager
    @Binding var enableAppleHealth: Bool
    @Binding var enableOura: Bool
    @Binding var ouraToken: String
    @Binding var enableWhoop: Bool
    @Binding var whoopToken: String
    @Binding var enableHevy: Bool
    @Binding var hevyKey: String

    public init(
        state: AppStateManager,
        enableAppleHealth: Binding<Bool>,
        enableOura: Binding<Bool>,
        ouraToken: Binding<String>,
        enableWhoop: Binding<Bool>,
        whoopToken: Binding<String>,
        enableHevy: Binding<Bool>,
        hevyKey: Binding<String>
    ) {
        self.state = state
        self._enableAppleHealth = enableAppleHealth
        self._enableOura = enableOura
        self._ouraToken = ouraToken
        self._enableWhoop = enableWhoop
        self._whoopToken = whoopToken
        self._enableHevy = enableHevy
        self._hevyKey = hevyKey
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Wearables & Fitness Conditioning")
                    .font(.system(size: 14, weight: .bold))
                Text("Continuum reads morning readiness, HRV, and sleep recovery to dynamically adapt playlist intensity and tempo.")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(spacing: 12) {
                // 1. Apple HealthKit Card
                HStack(spacing: 12) {
                    Toggle("", isOn: $enableAppleHealth)
                        .labelsHidden()

                    ZStack {
                        RoundedRectangle(cornerRadius: 6)
                            .fill(Color.pink.opacity(0.18))
                            .frame(width: 32, height: 32)
                        Image(systemName: "heart.fill")
                            .foregroundColor(.pink)
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        Text("Apple HealthKit (Shortcuts & Watch)")
                            .font(.system(size: 12, weight: .bold))
                        Text("Local HRV, resting heart rate, active energy, and vitals synced from HealthKit.")
                            .font(.system(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    Spacer()
                }
                .padding(12)
                .themeCard(theme: state.currentTheme)

                // 2. Oura Ring v2 Card
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 12) {
                        Toggle("", isOn: $enableOura)
                            .labelsHidden()

                        ZStack {
                            RoundedRectangle(cornerRadius: 6)
                                .fill(Color.cyan.opacity(0.18))
                                .frame(width: 32, height: 32)
                            Image(systemName: "circle.circle.fill")
                                .foregroundColor(.cyan)
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            Text("Oura Ring v2 (Cloud REST API)")
                                .font(.system(size: 12, weight: .bold))
                            Text("Nocturnal rMSSD HRV, Readiness Score, sleep staging, and temperature deviation.")
                                .font(.system(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                    }

                    if enableOura {
                        HStack(spacing: 8) {
                            Text("Oura Token:")
                                .font(.system(size: 10.5))
                                .foregroundColor(.cadenceSecondaryText)
                            SecureField("Oura Personal Access Token", text: $ouraToken)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                                .controlSize(.small)
                        }
                        .padding(.top, 4)
                    }
                }
                .padding(12)
                .themeCard(theme: state.currentTheme)

                // 3. WHOOP Card
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 12) {
                        Toggle("", isOn: $enableWhoop)
                            .labelsHidden()

                        ZStack {
                            RoundedRectangle(cornerRadius: 6)
                                .fill(Color.yellow.opacity(0.18))
                                .frame(width: 32, height: 32)
                            Image(systemName: "figure.run")
                                .foregroundColor(.yellow)
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            Text("WHOOP 4.0 Strap (OAuth API)")
                                .font(.system(size: 12, weight: .bold))
                            Text("Real-time physiological strain, recovery cycle, and sleep coaching.")
                                .font(.system(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                    }

                    if enableWhoop {
                        HStack(spacing: 8) {
                            Text("Token:")
                                .font(.system(size: 10.5))
                                .foregroundColor(.cadenceSecondaryText)
                            SecureField("WHOOP Developer Token", text: $whoopToken)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                                .controlSize(.small)
                        }
                        .padding(.top, 4)
                    }
                }
                .padding(12)
                .themeCard(theme: state.currentTheme)

                // 4. Hevy Workout Sync Card
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 12) {
                        Toggle("", isOn: $enableHevy)
                            .labelsHidden()

                        ZStack {
                            RoundedRectangle(cornerRadius: 6)
                                .fill(Color.orange.opacity(0.18))
                                .frame(width: 32, height: 32)
                            Image(systemName: "dumbbell.fill")
                                .foregroundColor(.orange)
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            Text("Hevy Strength Tracker")
                                .font(.system(size: 12, weight: .bold))
                            Text("Syncs scheduled workout routines and exercise context to guide playlist energy and acoustic pacing.")
                                .font(.system(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer()
                    }

                    if enableHevy {
                        HStack(spacing: 8) {
                            Text("API Key:")
                                .font(.system(size: 10.5))
                                .foregroundColor(.cadenceSecondaryText)
                            SecureField("Hevy Pro API Key", text: $hevyKey)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                                .controlSize(.small)
                        }
                        .padding(.top, 4)
                    }
                }
                .padding(12)
                .themeCard(theme: state.currentTheme)
            }
        }
    }
}

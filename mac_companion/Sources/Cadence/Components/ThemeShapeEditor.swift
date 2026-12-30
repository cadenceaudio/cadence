import SwiftUI
import AppKit

public enum ThemeEditorMode: String, CaseIterable, Identifiable {
    case light = "Light"
    case dark = "Dark"
    case both = "Both"

    public var id: String { rawValue }
}

/// Dedicated Granular Theme Shape, Mode Overrides, and Contrast Editor.
public struct ThemeShapeEditor: View {
    @Binding public var editMode: ThemeEditorMode
    @Binding public var lightOverrides: ThemeModeOverrides
    @Binding public var darkOverrides: ThemeModeOverrides
    @Binding public var shapeStyle: ThemeShapeStyle
    @Binding public var cardRadius: CGFloat
    @Binding public var controlRadius: CGFloat
    @Binding public var shadowStrength: Double
    @Binding public var labelStyle: ThemeLabelStyle

    // Shared "Both" Bindings
    @Binding public var customPrimaryColor: Color
    @Binding public var customSecondaryColor: Color
    @Binding public var customWaveformColor: Color
    @Binding public var customCardBorderColor: Color
    @Binding public var customWellWashColor: Color
    @Binding public var customBadgeFillColor: Color
    @Binding public var customPrimarySurfaceColor: Color
    @Binding public var customTextColor: Color

    public var onResetShape: () -> Void
    public var onResetColors: () -> Void

    public init(
        editMode: Binding<ThemeEditorMode>,
        lightOverrides: Binding<ThemeModeOverrides>,
        darkOverrides: Binding<ThemeModeOverrides>,
        shapeStyle: Binding<ThemeShapeStyle>,
        cardRadius: Binding<CGFloat>,
        controlRadius: Binding<CGFloat>,
        shadowStrength: Binding<Double>,
        labelStyle: Binding<ThemeLabelStyle>,
        customPrimaryColor: Binding<Color>,
        customSecondaryColor: Binding<Color>,
        customWaveformColor: Binding<Color>,
        customCardBorderColor: Binding<Color>,
        customWellWashColor: Binding<Color>,
        customBadgeFillColor: Binding<Color>,
        customPrimarySurfaceColor: Binding<Color>,
        customTextColor: Binding<Color>,
        onResetShape: @escaping () -> Void,
        onResetColors: @escaping () -> Void
    ) {
        self._editMode = editMode
        self._lightOverrides = lightOverrides
        self._darkOverrides = darkOverrides
        self._shapeStyle = shapeStyle
        self._cardRadius = cardRadius
        self._controlRadius = controlRadius
        self._shadowStrength = shadowStrength
        self._labelStyle = labelStyle
        self._customPrimaryColor = customPrimaryColor
        self._customSecondaryColor = customSecondaryColor
        self._customWaveformColor = customWaveformColor
        self._customCardBorderColor = customCardBorderColor
        self._customWellWashColor = customWellWashColor
        self._customBadgeFillColor = customBadgeFillColor
        self._customPrimarySurfaceColor = customPrimarySurfaceColor
        self._customTextColor = customTextColor
        self.onResetShape = onResetShape
        self.onResetColors = onResetColors
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            // Mode Selector Bar
            HStack {
                Text("MODE ASSIGNMENT:")
                    .themeSectionLabel()
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                Picker("Edit Mode", selection: $editMode) {
                    ForEach(ThemeEditorMode.allCases) { mode in
                        Text(mode.rawValue).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .frame(width: 220)
            }

            Divider().opacity(0.4)

            // Shape & Metrics Section
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("SHAPE & RADII ARCHITECTURE")
                        .themeSectionLabel()
                        .foregroundColor(.cadenceSecondaryText)
                    Spacer()
                    Button("Reset Radii") { onResetShape() }
                        .buttonStyle(.borderless)
                        .font(.caption2)
                        .foregroundColor(.secondary)
                }

                HStack(spacing: 16) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Style Preset:")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Picker("Shape Style", selection: $shapeStyle) {
                            ForEach(ThemeShapeStyle.allCases, id: \.self) { style in
                                Text(style.displayName).tag(style)
                            }
                        }
                        .pickerStyle(.segmented)
                        .onChange(of: shapeStyle) { newStyle in
                            cardRadius = newStyle.cardRadius
                            controlRadius = newStyle.controlRadius
                        }
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        Text("Label Typography:")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Picker("Label Style", selection: $labelStyle) {
                            ForEach(ThemeLabelStyle.allCases, id: \.self) { style in
                                Text(style.displayName).tag(style)
                            }
                        }
                        .pickerStyle(.segmented)
                    }
                }

                HStack(spacing: 18) {
                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text("Card Radius:")
                                .font(.caption2)
                            Spacer()
                            Text("\(Int(cardRadius))pt")
                                .font(.caption2.monospaced())
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Slider(value: $cardRadius, in: 0...28, step: 1)
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text("Control Radius:")
                                .font(.caption2)
                            Spacer()
                            Text("\(Int(controlRadius))pt")
                                .font(.caption2.monospaced())
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Slider(value: $controlRadius, in: 0...24, step: 1)
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text("Light Shadow:")
                                .font(.caption2)
                            Spacer()
                            Text("\(Int(shadowStrength * 100))%")
                                .font(.caption2.monospaced())
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Slider(value: $shadowStrength, in: 0.0...2.0, step: 0.1)
                    }
                }
            }

            Divider().opacity(0.4)

            // Color Overrides Section
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("COLOR TOKENS (\(editMode.rawValue.uppercased()))")
                        .themeSectionLabel()
                        .foregroundColor(.cadenceSecondaryText)
                    Spacer()
                    Button("Reset Colors") { onResetColors() }
                        .buttonStyle(.borderless)
                        .font(.caption2)
                        .foregroundColor(.secondary)
                }

                Group {
                    switch editMode {
                    case .light:
                        modeColorGrid(for: .light)
                    case .dark:
                        modeColorGrid(for: .dark)
                    case .both:
                        bothColorGrid
                    }
                }
                .id(editMode)
            }
        }
    }

    // MARK: - Per-Mode Color Grid (Light / Dark)
    @ViewBuilder
    private func modeColorGrid(for mode: AppearanceModeKey) -> some View {
        let isLight = (mode == .light)
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 20), GridItem(.flexible(), spacing: 20)], spacing: 10) {
            colorTokenRow(label: "Canvas Background", selection: modeBinding(key: \.canvasHex, isLight: isLight, fallback: isLight ? "#f5f5f5" : "#0a0a0b"), supportsOpacity: false)

            colorTokenRow(label: "Sidebar Background", selection: modeBinding(key: \.sidebarHex, isLight: isLight, fallback: isLight ? "#fafafa" : "#111113"), supportsOpacity: false)

            colorTokenRow(label: "Card Surface", selection: modeBinding(key: \.cardHex, isLight: isLight, fallback: isLight ? "#ffffff" : "#171719"), supportsOpacity: false)

            colorTokenRow(label: "Hairline Border", selection: modeBinding(key: \.borderHex, isLight: isLight, fallback: isLight ? "#e5e5e5" : "#28282b"), supportsOpacity: false)

            colorTokenRow(label: "Badge Fill", selection: modeBinding(key: \.badgeFillHex, isLight: isLight, fallback: isLight ? "#ecece8" : "#242426"), supportsOpacity: false)

            colorTokenRow(label: "Recessed Well Fill", selection: modeBinding(key: \.wellHex, isLight: isLight, fallback: isLight ? "#f0ede8" : "#202023"), supportsOpacity: false)

            colorTokenRow(label: "Primary Text Color", selection: modeBinding(key: \.textHex, isLight: isLight, fallback: isLight ? "#14151a" : "#ffffff"), supportsOpacity: false)

            colorTokenRow(label: "Accent Tint", selection: modeBinding(key: \.accentHex, isLight: isLight, fallback: customPrimaryColor.toHex()), supportsOpacity: false)
        }
    }

    // MARK: - Shared Both Grid (Feeds Legacy Hexes)
    private var bothColorGrid: some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 20), GridItem(.flexible(), spacing: 20)], spacing: 10) {
            colorTokenRow(label: "Primary Accent (Buttons & Active Tab)", selection: $customPrimaryColor, supportsOpacity: false)

            colorTokenRow(label: "Secondary Accent (Source & Tag Pills)", selection: $customSecondaryColor, supportsOpacity: false)

            colorTokenRow(label: "Visualizer & Chart Bars", selection: $customWaveformColor, supportsOpacity: false)

            colorTokenRow(label: "Primary Text Color", selection: $customTextColor, supportsOpacity: false)

            colorTokenRow(label: "Status Badge Fill", selection: $customBadgeFillColor, supportsOpacity: false)

            colorTokenRow(label: "Outer Card Border", selection: $customCardBorderColor, supportsOpacity: false)

            colorTokenRow(label: "Outer Card Surface", selection: $customPrimarySurfaceColor, supportsOpacity: false)

            colorTokenRow(label: "Inner Well & Row Surface", selection: $customWellWashColor, supportsOpacity: false)
        }
    }

    @ViewBuilder
    private func colorTokenRow(label: String, selection: Binding<Color>, supportsOpacity: Bool) -> some View {
        HStack(spacing: 8) {
            Text(label)
                .font(.cadenceSystem(size: 11, weight: .medium))
                .foregroundColor(.primary)
                .lineLimit(1)
                .truncationMode(.tail)
            Spacer(minLength: 8)
            ColorPicker("", selection: selection, supportsOpacity: supportsOpacity)
                .labelsHidden()
                .frame(width: 28, height: 22, alignment: .trailing)
        }
    }

    private func modeBinding(key: WritableKeyPath<ThemeModeOverrides, String?>, isLight: Bool, fallback: String) -> Binding<Color> {
        Binding<Color>(
            get: {
                let hex = isLight ? lightOverrides[keyPath: key] : darkOverrides[keyPath: key]
                if let h = hex, !h.isEmpty { return Color(hex: h) }
                return Color(hex: fallback)
            },
            set: { newColor in
                if isLight {
                    lightOverrides[keyPath: key] = newColor.toHex()
                } else {
                    darkOverrides[keyPath: key] = newColor.toHex()
                }
            }
        )
    }

    public enum AppearanceModeKey {
        case light
        case dark
    }
}

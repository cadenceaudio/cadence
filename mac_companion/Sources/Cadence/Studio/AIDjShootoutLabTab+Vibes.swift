import SwiftUI

extension AIDjShootoutLabTab {
    // MARK: - Section 2: Vibe Archetypes Taxonomy Card (Dual Presentation: 4x4 Matrix vs Category Tabs)
    var vibeArchetypesMatrixCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: "circle.grid.3x3.fill")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.purple)
                Text("16 VIBE ARCHETYPES TAXONOMY")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                Spacer()

                // 1-Click Vibe View Style Toggle Button (Synchronized with Menu App)
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        let nextStyle: VibePresetViewStyle = (layoutConfig.vibeViewStyle == .matrix4x3) ? .segmentedTabs : .matrix4x3
                        layoutConfig.setVibeViewStyle(nextStyle)
                    }
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: layoutConfig.vibeViewStyle.iconName)
                            .font(.cadenceSystem(size: 10, weight: .semibold))
                        Text(layoutConfig.vibeViewStyle == .matrix4x3 ? "4×4 Matrix" : "Category Tabs")
                            .font(.cadenceSystem(size: 10, weight: .medium))
                    }
                    .foregroundColor(state.currentTheme.actionTint.opacity(0.9))
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3.5)
                    .background(RoundedRectangle(cornerRadius: 5).fill(state.currentTheme.actionTint.opacity(0.12)))
                }
                .buttonStyle(.plain)
                .help("Switch Vibe Preset Layout: Currently \(layoutConfig.vibeViewStyle.displayName). Click to toggle between 4×4 Matrix and Category Tabs.")

                if selectedArchetypeId != nil {
                    Button(action: { selectedArchetypeId = nil }) {
                        Text("Clear Selection")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .buttonStyle(.plain)
                }
            }

            if layoutConfig.vibeViewStyle == .segmentedTabs {
                vibeSegmentedTabsView
            } else {
                vibeMatrix4x3View
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    // Option A: 4x4 Matrix Layout
    private var vibeMatrix4x3View: some View {
        LazyVGrid(columns: [
            GridItem(.flexible(), spacing: 8),
            GridItem(.flexible(), spacing: 8),
            GridItem(.flexible(), spacing: 8),
            GridItem(.flexible(), spacing: 8)
        ], spacing: 8) {
            ForEach(VibePresetData.allPresets) { preset in
                vibeArchetypeCell(preset: preset, isRich: false)
            }
        }
    }

    // Option B: Segmented Category Tabs Layout
    private var vibeSegmentedTabsView: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                ForEach(["Athletic", "Atmospheric", "Cognitive", "Restorative"], id: \.self) { cat in
                    let isTabActive = (selectedVibeCategory == cat)
                    let hasSelectedPresetInCat = VibePresetData.allPresets.contains { $0.category == cat && $0.id == selectedArchetypeId }

                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.14)) {
                            selectedVibeCategory = cat
                        }
                    }) {
                        HStack(spacing: 4) {
                            if hasSelectedPresetInCat {
                                Circle()
                                    .fill(state.currentTheme.actionTint)
                                    .frame(width: 5, height: 5)
                            }
                            Text(cat)
                                .font(.cadenceSystem(size: 10, weight: isTabActive ? .bold : .medium))
                                .lineLimit(1)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 5)
                        .background(
                            state.currentTheme.shape(for: .nested)
                                .fill(isTabActive ? state.currentTheme.actionTint.opacity(0.18) : state.currentTheme.insetFill)
                        )
                        .overlay(
                            state.currentTheme.shape(for: .nested)
                                .strokeBorder(isTabActive ? state.currentTheme.actionTint.opacity(0.45) : state.currentTheme.hairline, lineWidth: 1)
                        )
                        .foregroundColor(isTabActive ? state.currentTheme.actionTint : .secondary)
                    }
                    .buttonStyle(.plain)
                }
            }

            let categoryPresets = VibePresetData.allPresets.filter { $0.category == selectedVibeCategory }
            LazyVGrid(columns: [
                GridItem(.flexible(), spacing: 8),
                GridItem(.flexible(), spacing: 8),
                GridItem(.flexible(), spacing: 8)
            ], spacing: 8) {
                ForEach(categoryPresets) { preset in
                    vibeArchetypeCell(preset: preset, isRich: true)
                }
            }
        }
    }

    @ViewBuilder
    private func vibeArchetypeCell(preset: VibePresetData, isRich: Bool) -> some View {
        let isSelected = (selectedArchetypeId == preset.id)
        Button(action: {
            if selectedArchetypeId == preset.id {
                selectedArchetypeId = nil
            } else {
                selectedArchetypeId = preset.id
                selectedVibeCategory = preset.category
                promptText = preset.name
            }
        }) {
            VStack(alignment: .leading, spacing: isRich ? 4 : 3) {
                HStack(spacing: 5) {
                    Image(systemName: preset.icon)
                        .font(.cadenceSystem(size: isRich ? 11 : 10, weight: .bold))
                        .foregroundColor(isSelected ? state.currentTheme.actionTint : .secondary)
                    Text(preset.name)
                        .font(.cadenceSystem(size: isRich ? 10.5 : 10, weight: isSelected ? .bold : .semibold))
                        .foregroundColor(isSelected ? state.currentTheme.actionTint : .primary)
                        .lineLimit(1)
                    if isRich {
                        Spacer(minLength: 0)
                        Text(preset.category.uppercased())
                            .font(.cadenceSystem(size: 8, weight: .bold))
                            .foregroundColor(.secondary.opacity(0.7))
                            .padding(.horizontal, 4)
                            .padding(.vertical, 1.5)
                            .background(Color.primary.opacity(0.05))
                            .cornerRadius(3)
                    }
                }
                Text(preset.pacing)
                    .font(.cadenceSystem(size: isRich ? 8.5 : 8))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)

                if isRich && !preset.context.isEmpty {
                    Text("Best for: \(preset.context)")
                        .font(.cadenceSystem(size: 8))
                        .foregroundColor(isSelected ? state.currentTheme.actionTint.opacity(0.85) : .secondary.opacity(0.75))
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(isRich ? 9 : 8)
            .frame(maxWidth: .infinity, minHeight: isRich ? 58 : 48, alignment: .topLeading)
            .background(
                state.currentTheme.shape(for: .nested)
                    .fill(isSelected ? state.currentTheme.actionTint.opacity(0.16) : state.currentTheme.insetFill)
            )
            .overlay(
                state.currentTheme.shape(for: .nested)
                    .stroke(isSelected ? state.currentTheme.actionTint.opacity(0.5) : state.currentTheme.hairline, lineWidth: 1)
            )
        }
        .buttonStyle(.plain)
        .help("\(preset.name) (\(preset.category))\n\nPacing: \(preset.pacing)\nBest For: \(preset.context)")
    }
}

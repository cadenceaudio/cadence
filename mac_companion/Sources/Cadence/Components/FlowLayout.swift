import SwiftUI

/// Flexible horizontal wrapping layout for pills, badges, and action buttons.
/// Subviews flow horizontally, center vertically within each row by default, and wrap without clipping.
public struct FlowLayout: Layout {
    public var horizontalSpacing: CGFloat
    public var verticalSpacing: CGFloat
    public var rowAlignment: VerticalAlignment

    public init(spacing: CGFloat = 6, rowAlignment: VerticalAlignment = .center) {
        self.horizontalSpacing = spacing
        self.verticalSpacing = spacing
        self.rowAlignment = rowAlignment
    }

    public init(
        horizontalSpacing: CGFloat = 6,
        verticalSpacing: CGFloat = 6,
        rowAlignment: VerticalAlignment = .center
    ) {
        self.horizontalSpacing = horizontalSpacing
        self.verticalSpacing = verticalSpacing
        self.rowAlignment = rowAlignment
    }

    private struct RowItem {
        let subview: LayoutSubview
        let size: CGSize
        let x: CGFloat
    }

    private struct Row {
        var items: [RowItem]
        var height: CGFloat
        var width: CGFloat
    }

    private func computeRows(maxWidth: CGFloat, subviews: Subviews) -> [Row] {
        var rows: [Row] = []
        var currentItems: [RowItem] = []
        var currentX: CGFloat = 0
        var lineHeight: CGFloat = 0

        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if currentX + size.width > maxWidth, !currentItems.isEmpty {
                rows.append(Row(items: currentItems, height: lineHeight, width: currentX - horizontalSpacing))
                currentItems = []
                currentX = 0
                lineHeight = 0
            }
            currentItems.append(RowItem(subview: subview, size: size, x: currentX))
            currentX += size.width + horizontalSpacing
            lineHeight = max(lineHeight, size.height)
        }
        if !currentItems.isEmpty {
            rows.append(Row(items: currentItems, height: lineHeight, width: currentX - horizontalSpacing))
        }
        return rows
    }

    public func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxWidth = proposal.width ?? .greatestFiniteMagnitude
        let rows = computeRows(maxWidth: maxWidth, subviews: subviews)
        let maxLineWidth = rows.map(\.width).max() ?? 0
        let totalHeight = rows.reduce(CGFloat(0)) { $0 + $1.height }
            + CGFloat(max(0, rows.count - 1)) * verticalSpacing
        return CGSize(width: proposal.width ?? maxLineWidth, height: totalHeight)
    }

    public func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let rows = computeRows(maxWidth: bounds.width, subviews: subviews)
        var currentY = bounds.minY

        for row in rows {
            for item in row.items {
                let yOffset: CGFloat
                switch rowAlignment {
                case .top:
                    yOffset = 0
                case .bottom:
                    yOffset = row.height - item.size.height
                default:
                    yOffset = (row.height - item.size.height) / 2
                }
                item.subview.place(
                    at: CGPoint(x: bounds.minX + item.x, y: currentY + yOffset),
                    proposal: ProposedViewSize(item.size)
                )
            }
            currentY += row.height + verticalSpacing
        }
    }
}

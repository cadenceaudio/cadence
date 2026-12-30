import SwiftUI

extension CrateDiggerStudioTab {
    var wishlistView: some View {
        let acquiredCount = wishlistItems.filter { ($0.inLibrary ?? false) || ($0.libraryTrackCount ?? 0) > 0 }.count
        return ScrollView {
            VStack(alignment: .leading, spacing: spacing.sectionGap) {
                HStack(spacing: 8) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Crate Digger Wish List")
                            .font(.headline)
                            .fontWeight(.bold)
                        Text("\(wishlistItems.count) artists bookmarked for catalog acquisition")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    Spacer()

                    if acquiredCount > 0 {
                        Button(action: clearAcquiredWishlistAction) {
                            HStack(spacing: 4) {
                                Image(systemName: "checkmark.circle.fill")
                                Text("Clear Acquired (\(acquiredCount))")
                            }
                            .font(.cadenceSystem(size: 11, weight: .medium))
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(Color.green.opacity(0.14))
                            .foregroundColor(.green)
                            .cornerRadius(6)
                        }
                        .buttonStyle(.plain)
                        .help("Remove wish list artists that are now present in your library")
                    }

                    Button(action: copyWishlistMarkdown) {
                        HStack(spacing: 4) {
                            Image(systemName: copiedWishlist ? "checkmark" : "doc.on.doc")
                            Text(copiedWishlist ? "Copied!" : "Copy Markdown")
                        }
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(state.currentTheme.cardSurface)
                        .cornerRadius(6)
                        .overlay(
                            RoundedRectangle(cornerRadius: 6)
                                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                        )
                    }
                    .buttonStyle(.plain)
                }

                if wishlistItems.isEmpty {
                    VStack(spacing: 12) {
                        Spacer()
                        Image(systemName: "star.slash")
                            .font(.cadenceSystem(size: 36))
                            .foregroundColor(.cadenceSecondaryText)
                        Text("No bookmarked artists yet.")
                            .font(.callout)
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Click the star icon on any discovered unowned artist card to add them to your wish list.")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                    }
                    .frame(maxWidth: .infinity, minHeight: 300)
                } else {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 420), spacing: 14)], spacing: 14) {
                        ForEach(wishlistItems) { item in
                            wishlistCard(item)
                        }
                    }
                }
            }
            .padding(spacing.outerPadding)
            .textSelection(.enabled)
        }
    }

    func wishlistCard(_ item: WishlistItem) -> some View {
        let trackCount = item.libraryTrackCount ?? 0
        let inLib = (item.inLibrary ?? false) || trackCount > 0
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text(item.artistName)
                    .font(.title3)
                    .fontWeight(.bold)
                if inLib {
                    let countText = trackCount > 0 ? " (\(trackCount) \(trackCount == 1 ? "track" : "tracks"))" : ""
                    HStack(spacing: 3) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.cadenceSystem(size: 10))
                        Text("In Library\(countText)")
                            .font(.cadenceSystem(size: 10.5, weight: .semibold))
                            .lineLimit(1)
                            .fixedSize(horizontal: true, vertical: false)
                    }
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(Color.green.opacity(0.14))
                    .foregroundColor(.green)
                    .cornerRadius(999)
                }
                Spacer()
                Button(action: {
                    removeFromWishlistAction(item.artistName)
                }) {
                    Image(systemName: "trash")
                        .font(.cadenceSystem(size: 12))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .buttonStyle(.plain)
                .help("Remove from wish list")
            }

            if let connected = item.connectedLibraryArtists, !connected.isEmpty {
                Text("Kinship: \(connected.joined(separator: ", "))")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
            }

            if let albums = item.essentialAlbums, !albums.isEmpty {
                ForEach(albums) { alb in
                    HStack(spacing: 6) {
                        Image(systemName: "opticaldisc")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(state.currentTheme.actionTint)
                        Text("\(alb.albumTitle) (\(String(alb.releaseYear)))")
                            .font(.cadenceSystem(size: 11.5, weight: .semibold))
                    }
                }
            }

            FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                if inLib {
                    Button(action: {
                        state.generatePlaylist(
                            prompt: "Curate an engaging mix featuring \(item.artistName) and closely related artists from my library.",
                            useSelectedRoutine: false
                        )
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: "sparkles")
                                .font(.cadenceSystem(size: 9))
                            Text("Curate Mix")
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                                .lineLimit(1)
                                .fixedSize(horizontal: true, vertical: false)
                        }
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(state.currentTheme.actionTint.opacity(0.16))
                        .foregroundColor(state.currentTheme.actionTint)
                        .cornerRadius(4)
                    }
                    .buttonStyle(.plain)
                    .disabled(state.isGenerating)
                }
                let encArt = item.artistName.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
                externalLinkButton("Bandcamp", icon: "waveform", url: "https://bandcamp.com/search?q=\(encArt)")
                externalLinkButton("RateYourMusic", icon: "star.leadinghalf.filled", url: "https://rateyourmusic.com/search?searchterm=\(encArt)")
            }
        }
        .padding(12)
        .background(state.currentTheme.cardSurface)
        .cornerRadius(8)
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
        )
    }

    func toggleBookmark(_ artist: UnownedArtistDiscovery) {
        let isBookmarked = wishlistItems.contains(where: { $0.artistName.lowercased() == artist.artistName.lowercased() })
        if isBookmarked {
            removeFromWishlistAction(artist.artistName)
        } else {
            if let data = try? JSONEncoder().encode(artist),
               let jsonStr = String(data: data, encoding: .utf8) {
                let path = state.repoPath
                DispatchQueue.global(qos: .userInitiated).async {
                    _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--wishlist-add", jsonStr])
                    self.loadWishlist()
                }
            }
        }
    }

    func removeFromWishlistAction(_ artistName: String) {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--wishlist-remove", artistName])
            self.loadWishlist()
        }
    }

    func clearAcquiredWishlistAction() {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--wishlist-clear-acquired"])
            self.loadWishlist()
        }
    }

    func dismissArtistAction(_ artistName: String) {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--wishlist-dismiss", artistName])
            DispatchQueue.main.async {
                self.unownedArtists.removeAll(where: { $0.artistName.lowercased() == artistName.lowercased() })
            }
        }
    }

    func copyWishlistMarkdown() {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--wishlist-export"])
            if res.exitCode == 0, let data = res.output.data(using: .utf8) {
                if let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                   let md = root["markdown"] as? String {
                    DispatchQueue.main.async {
                        let pasteboard = NSPasteboard.general
                        pasteboard.clearContents()
                        pasteboard.setString(md, forType: .string)
                        self.copiedWishlist = true
                        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
                            self.copiedWishlist = false
                        }
                    }
                }
            }
        }
    }
}

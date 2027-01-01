# The X-Files library move

The move puts the series in `/volume2/video/shows/The X-Files (1993)`.
It keeps the two theatrical films in separate folders under `/volume2/video/movies`.
Season featurettes stay with their seasons. Each video keeps its matching trickplay folder and art.

## Operator steps

From merged `main`, run the read-only plan first:

```bash
python3 scripts/move-nas-xfiles.py plan
```

The plan must show 217 episodes in 11 seasons, two films, 407 video files, and no destination collision.
It must also count the existing trickplay tiles. Do not apply while Jellyfin processes an X-Files item.
Do not create the TV Shows library until the move has finished.

```bash
python3 scripts/move-nas-xfiles.py apply
python3 scripts/move-nas-xfiles.py verify
```

The script renames files and folders on the same NAS volume. It does not copy videos or edit Jellyfin settings.
It moves old movie-type NFO files to an archive outside the Movies and TV Shows library roots.
The journal and NFO files live at `/volume2/video/.jellyfin-migrations/xfiles-2027-01-01`.
Verification checks device, inode, size, and modification time for the files in the plan.

If a write or verification fails, the script reverses the moves it recorded.
Use `python3 scripts/move-nas-xfiles.py rollback` only after separate approval.
If the user already created the TV Shows library, have them remove that library from Jellyfin before a rollback.
Do not use a delete-media action. Keep the archive outside all library roots.

## Create the library in Jellyfin

1. Open **Dashboard → Libraries → Add Media Library**. Set the content type to **TV Shows**.
2. Name the library **TV Shows**. Add `/volume2/video/shows` as its folder.
   This includes _Mysteries of Paris_. Use the parent folder, not the X-Files show folder.
3. Leave a TV metadata downloader enabled. Choose your preferred language and country.
   Let Jellyfin match **The X-Files (1993)** as one series before you save NFO metadata.
   If the match is wrong, use **Identify** on the series, not on each episode.
4. Open the advanced library settings. Turn on **Enable trickplay image extraction** and
   **Save trickplay images next to media**. Leave the server's current width and tile grid unchanged.
5. To queue trickplay on the first scan, also enable **Extract trickplay images during the library scan**.
   For a quiet first scan, leave that option off. Run the ordinary **Generate Trickplay Images** task later.
   That task can also process other libraries with trickplay enabled.
6. Leave **Replace existing trickplay images** off. A normal refresh can import the 57 episodes with saved tiles.
   It can generate tiles for the episodes that have none. Do not delete the adjacent `.trickplay` folders.

## Check the result

- Open **TV Shows → The X-Files**. Check 11 seasons and 217 main episodes.
- Check that episode titles and plots came from the correct series. Movie records in the old location should
  disappear after the Movies library rescan.
- Scrub an episode with saved tiles. Then verify that a missing episode receives new tiles from the worker.
  Compare the import log or tile requests before concluding that Jellyfin reused them.
- Keep the two theatrical films in **Movies**. An optional manual collection can link the series and both films.

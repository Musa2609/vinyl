import discord
from discord.ext import commands
import asyncio
import random
from utils.ytdlp import fetch

IDLE_TIMEOUT = 120  # seconds

class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.queues = {}        # guild_id -> list[(url, title)]
        self.now_playing = {}   # guild_id -> (url, title)
        self.loop_mode = {}     # guild_id -> "off" | "song" | "queue"
        self.idle_tasks = {}    # guild_id -> asyncio.Task

    # ---------- helpers ----------

    def get_queue(self, guild_id):
        if guild_id not in self.queues:
            self.queues[guild_id] = []
        return self.queues[guild_id]

    def get_loop_mode(self, guild_id):
        return self.loop_mode.get(guild_id, "off")

    def cancel_idle_task(self, guild_id):
        task = self.idle_tasks.pop(guild_id, None)
        if task:
            task.cancel()

    async def start_idle_timer(self, ctx):
        async def idle():
            await asyncio.sleep(IDLE_TIMEOUT)
            if ctx.voice_client and not ctx.voice_client.is_playing():
                await ctx.voice_client.disconnect()
                self.queues.pop(ctx.guild.id, None)
                self.now_playing.pop(ctx.guild.id, None)
                self.loop_mode.pop(ctx.guild.id, None)

        self.cancel_idle_task(ctx.guild.id)
        self.idle_tasks[ctx.guild.id] = asyncio.create_task(idle())

    async def play_next(self, ctx):
        guild_id = ctx.guild.id
        queue = self.get_queue(guild_id)
        loop = self.get_loop_mode(guild_id)

        # loop current song
        if loop == "song" and guild_id in self.now_playing:
            url, title = self.now_playing[guild_id]

        else:
            if not queue:
                self.now_playing.pop(guild_id, None)
                await self.start_idle_timer(ctx)
                return

            url, title = queue.pop(0)

            # loop entire queue
            if loop == "queue":
                queue.append((url, title))

            self.now_playing[guild_id] = (url, title)

        source = discord.FFmpegPCMAudio(
            url,
            before_options="-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
            options="-vn"
        )

        ctx.voice_client.play(
            source,
            after=lambda e: asyncio.run_coroutine_threadsafe(
                self.play_next(ctx), self.bot.loop
            )
        )

        await ctx.followup.send(f"▶️ Now playing **{title}**")

    # ---------- commands ----------

    @commands.slash_command(name="play", description="Play a song or add to queue")
    async def play(self, ctx, query: str):
        await ctx.defer()

        if not ctx.author.voice:
            await ctx.followup.send("❌ Join a voice channel first.")
            return

        if not ctx.voice_client:
            await ctx.author.voice.channel.connect()

        self.cancel_idle_task(ctx.guild.id)

        try:
            url, title = await asyncio.to_thread(fetch, query)
        except Exception:
            await ctx.followup.send("❌ Failed to fetch this track.")
            return

        queue = self.get_queue(ctx.guild.id)
        queue.append((url, title))

        if not ctx.voice_client.is_playing():
            await self.play_next(ctx)
        else:
            await ctx.followup.send(f"➕ Added to queue: **{title}**")

    @commands.slash_command(name="loop", description="Set loop mode")
    async def loop(self, ctx, mode: str):
        mode = mode.lower()
        if mode not in ("off", "song", "queue"):
            await ctx.respond("❌ Modes: off | song | queue")
            return

        self.loop_mode[ctx.guild.id] = mode
        await ctx.respond(f"🔁 Loop mode set to **{mode}**")

    @commands.slash_command(name="shuffle", description="Shuffle the queue")
    async def shuffle(self, ctx):
        queue = self.get_queue(ctx.guild.id)

        if len(queue) < 2:
            await ctx.respond("❌ Not enough songs to shuffle.")
            return

        random.shuffle(queue)
        await ctx.respond("🔀 Queue shuffled.")

    @commands.slash_command(name="skip", description="Skip current song")
    async def skip(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.respond("⏭️ Skipped.")
        else:
            await ctx.respond("❌ Nothing is playing.")

    @commands.slash_command(name="queue", description="Show song queue")
    async def queue_cmd(self, ctx):
        queue = self.get_queue(ctx.guild.id)

        if not queue:
            await ctx.respond("📭 Queue is empty.")
            return

        text = "\n".join(
            f"{i+1}. {title}" for i, (_, title) in enumerate(queue)
        )
        await ctx.respond(f"📜 **Queue:**\n{text}")

    @commands.slash_command(name="nowplaying", description="Show current song")
    async def nowplaying(self, ctx):
        song = self.now_playing.get(ctx.guild.id)

        if not song:
            await ctx.respond("❌ Nothing is playing.")
            return

        _, title = song
        await ctx.respond(f"🎶 Now playing **{title}**")

    @commands.slash_command(name="clear", description="Clear the queue")
    async def clear(self, ctx):
        self.queues.pop(ctx.guild.id, None)
        await ctx.respond("🗑️ Queue cleared.")

    @commands.slash_command(name="pause", description="Pause playback")
    async def pause(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.respond("⏸️ Paused.")
        else:
            await ctx.respond("❌ Nothing is playing.")

    @commands.slash_command(name="resume", description="Resume playback")
    async def resume(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.respond("▶️ Resumed.")
        else:
            await ctx.respond("❌ Nothing is paused.")

    @commands.slash_command(name="leave", description="Disconnect the bot")
    async def leave(self, ctx):
        if ctx.voice_client:
            self.cancel_idle_task(ctx.guild.id)
            self.queues.pop(ctx.guild.id, None)
            self.now_playing.pop(ctx.guild.id, None)
            self.loop_mode.pop(ctx.guild.id, None)
            await ctx.voice_client.disconnect()
            await ctx.respond("👋 Disconnected.")
        else:
            await ctx.respond("❌ Not in a voice channel.")

def setup(bot):
    bot.add_cog(Music(bot))


-- SPDX-License-Identifier: GPL-3.0-or-later
-- InfinityOS Chroma. Original mpv controller with a ModernX-style layout.
-- The desktop launcher uses pseudo-gui. Leave embedded players, CLI sessions,
-- explicit OSC choices and existing controller configurations alone.
local options = { enabled = true, timeout = 2.2 }
require("mp.options").read_options(options, "infinity-chroma")
local get, number, native = mp.get_property, mp.get_property_number, mp.get_property_native
if not options.enabled or get("options/player-operation-mode") ~= "pseudo-gui"
    or not native("osc") or native("option-info/osc/set-from-commandline")
    or mp.find_config_file("script-opts/osc.conf") then return end

local assdraw = require("mp.assdraw")
local overlay = mp.create_osd_overlay("ass-events")
local min, max, floor, fmt = math.min, math.max, math.floor, string.format
local white, dim, violet, ice, ink = "FCF9FF", "D6CDE7", "C9A9FF", "9CE1FF", "211839"
local ass, w, h, scale, mx, my, hover, drag, panel, controls
local visible, mode, last_move = false, "auto", mp.get_time()
local bottom, top, wake = "chroma-bar", "chroma-window", "chroma-motion"
local timer, active
local function limit(x, low, high) return max(low, min(x, high)) end
local function stamp(t)
    if not t then return "--:--" end
    t = floor(max(0, t))
    return (t >= 3600 and fmt("%d:", floor(t/3600)) or "") .. fmt("%02d:%02d", floor(t/60)%60, t%60)
end

-- libass uses BGR and inverted alpha. Keep coordinates in logical pixels.
local function event(x, y, color, alpha, align)
    ass:new_event()
    ass:pos(x, y)
    ass:an(align or 7)
    ass:append(fmt("{\\bord0\\shad0\\1c&H%s%s%s&\\alpha&H%02X&}",
        color:sub(5), color:sub(3,4), color:sub(1,2), alpha or 0))
end
local function rect(x,y,width,height,r,color,alpha,blur)
    if width <= 0 or height <= 0 then return end
    event(0,0,color,alpha)
    if blur then ass:append(fmt("{\\blur%d}", blur)) end
    ass:draw_start()
    ass:round_rect_cw(x,y,x+width,y+height,min(r,width/2,height/2))
    ass:draw_stop()
end
local function dot(x,y,r,color,alpha)
    rect(x-r,y-r,2*r,2*r,r,color,alpha)
end
local function label(x,y,s,size,color,align,stop)
    event(x,y,color or white,0,align or 5)
    ass:append(fmt("{\\fnIBM Plex Sans\\fs%d\\b600\\q2\\bord0.7\\3c&H1D1122&}",size))
    if stop then ass:append(fmt("{\\clip(0,0,%d,%d)}",floor(stop),h)) end
    ass:append(mp.command_native({"escape-ass", tostring(s)}))
end

-- Small vector glyphs drawn without external icon fonts.
local function path(x,y,color,points,stroke)
    event(0,0,color)
    if stroke then
        ass:append(fmt("{\\1a&HFF&\\3c&H%s%s%s&\\bord%.2f}",
            color:sub(5),color:sub(3,4),color:sub(1,2),stroke/2))
    end
    ass:draw_start()
    ass:move_to(x+points[1],y+points[2])
    for i=3,#points,2 do ass:line_to(x+points[i],y+points[i+1]) end
    -- Close a stroked polyline by retracing it, not by crossing the glyph.
    if stroke then
        for i=#points-3,1,-2 do ass:line_to(x+points[i],y+points[i+1]) end
    end
    ass:draw_stop()
end
local function triangle(x,y,d,color)
    path(x,y,color,{-5*d,-7,7*d,0,-5*d,7})
end
local function inside(b)
    return b and mx>=b.x and mx<b.x+b.w and my>=b.y and my<b.y+b.h
end
local function hit(x,y,width,height,click,slide,right)
    local box = {x=x, y=y, w=width, h=height, click=click, slide=slide, right=right}
    if inside(box) then hover=box return true end
end
local function button(x,y,click,right,width)
    width = width or 35
    if hit(x-width/2,y-17,width,34,click,nil,right) then
        rect(x-width/2,y-16,width,32,14,white,221)
        return violet
    end
    return white
end
local function command(...)
    local args = {...}
    return function() mp.command_native(args) end
end
local function select_menu(menu)
    return command("script-binding", "select/select-"..menu)
end
local function slider(x,y,length,value,change,color,tint)
    local fill = length * limit(value,0,1)
    rect(x,y-2,length,4,2,white,202)
    if tint then
        -- A violet to ice transition along the elapsed portion.
        for n=0,15 do
            local c=fmt("%02x%02xFF",201-3*n,169+3*n)
            rect(x+n*fill/16,y-2,fill/16+.45,4,0,c)
        end
    else
        rect(x,y-2,fill,4,2,color)
    end
    if change then
        local over=hit(x-4,y-11,length+8,22,nil,function(px,final)
            change(limit((px-x)/length,0,1),final)
        end)
        dot(x+fill,y,9,violet,140)
        dot(x+fill,y,over and 6 or 5,white)
        return over
    end
end

local function change_volume(value)
    mp.set_property_number("volume",min(number("volume-max",100),floor(value*100+.5)))
    mp.set_property_native("mute",false)
end
local function change_time(value,final)
    mp.commandv("seek",value*100,"absolute-percent",final and "exact" or "keyframes")
end
local function sound(x,y)
    local level=number("volume",0)
    local mute=native("mute") or level==0
    local c=button(x,y,command("cycle","mute"),select_menu("audio-device"))
    path(x,y,c,{-9,-3,-5,-3,0,-7,0,7,-5,3,-9,3})
    if mute then
        path(x,y,c,{4,-3,10,3},1.7)
        path(x,y,c,{4,3,10,-3},1.7)
    else
        path(x,y,c,{4,-3,5,0,4,3},1.7)
        path(x,y,c,{7,-6,9,0,7,6},1.7)
    end
    if w >= 680 then
        local length=min(86,w*.1)
        slider(x+25,y,length,mute and 0 or level/100,change_volume,violet)
        label(x+length+38,y,fmt("%d%%",mute and 0 or floor(level+.5)),14,dim,4)
    end
end
local function transport(x,y,chapters)
    local large=w>=580
    for _,d in ipairs({-1,1}) do
        if w>=410 then
            local a=x+d*(large and 97 or 52)
            local step = chapters and command("add","chapter",d)
                or command(d==1 and "playlist-next" or "playlist-prev")
            local c=button(a,y,step,select_menu(chapters and "chapter" or "playlist"))
            triangle(a-d*2,y,d,c)
            rect(a+d*7-1,y-7,2,14,1,c)
        end
        if large then
            local a=x+d*57
            local c=button(a,y,command("seek",5*d,"relative","exact"),command("seek",60*d))
            label(a,y+1,"5",13,c)
            path(a,y,c,{d*3,-8,0,-8,-d*6,-6,-d*9,0,-d*6,7,0,9,d*6,7,d*9,0},1.7)
            path(a,y,c,{d*2,-12,d*7,-8,d*2,-4})
        end
    end
    local over=hit(x-24,y-24,48,48,command("cycle","pause"))
    dot(x,y,23,over and "E4D4FF" or violet)
    if native("pause") then
        triangle(x+1,y,1,ink)
    else
        for _,d in ipairs({-1,1}) do rect(x+4*d-2,y-8,4,16,1,ink) end
    end
end
local function tools(x,y)
    local c=button(x,y,command("cycle","fullscreen"))
    local r=native("fullscreen") and 3 or 8
    for _,i in ipairs({-1,1}) do
        for _,j in ipairs({-1,1}) do
            path(x,y,c,{i*(11-r),j*r,i*r,j*r,i*r,j*(11-r)},2)
        end
    end
    x=x-37
    if w>=504 then
        c=button(x,y,select_menu("playlist"))
        for _,dy in ipairs({-6,0,6}) do rect(x-8,y+dy-1,dy==-6 and 16 or 9,2,1,c) end
        path(x,y,c,{4,-2,10,3,4,8})
        x=x-37
    end
    c=button(x,y,select_menu("sid"),command("cycle","sub"))
    path(x,y,c,{-9,-7,9,-7,9,7,-9,7,-9,-7},1.6)
    label(x,y,"CC",11,c)
    if native("sid") then rect(x-5,y+11,10,2,1,violet) end
    if w>=440 then
        x=x-37
        c=button(x,y,select_menu("aid"),command("cycle","audio"))
        path(x,y,c,{-4,4,-4,-5,7,-8,7,2},2)
        dot(x-6,y+5,3,c)
        dot(x+5,y+3,3,c)
    end
    if w>=706 then
        x=x-44
        c=button(x,y,command("cycle-values","speed","1","1.25","1.5","2","0.5","0.75"),
            command("set","speed","1"),50)
        label(x,y,fmt("%.3g×",number("speed",1)),15,c)
    end
end

local function window_bar(title)
    if native("fullscreen") or h<260 then return end
    rect(0,0,w,64,0,"070518",165,12)
    dot(34,32,14,"7342B3")
    triangle(35,32,1,white)
    local right=w-20
    if not native("border") or not native("title-bar") then
        right=w-30
        controls={x=w-127,y=14,w=115,h=36}
        for i,action in ipairs({command("quit"),command("cycle","window-maximized"),
                command("set","window-minimized","yes")}) do
            local x=right-(i-1)*39
            dot(x,32,15,white,225)
            local c=button(x,32,action)
            if i==1 then
                path(x,32,c,{-4,-4,4,4},1.6)
                path(x,32,c,{4,-4,-4,4},1.6)
            elseif i==2 then
                path(x,32,c,{-4,-4,4,-4,4,4,-4,4,-4,-4},1.5)
            else
                rect(x-4,32,8,1.5,0,c)
            end
        end
        right=controls.x-8
    end
    label(59,32,title,16,white,4,right)
end

local function draw()
    local width,height=mp.get_osd_size()
    if not width or width<1 or height<1 then return end
    -- Keep borderless window controls accessible even in a small player.
    scale=min(number("display-hidpi-scale",1),width/410,height/265)
    scale=max(scale,.01)
    w,h=floor(width/scale),floor(height/scale)
    mx,my=mp.get_mouse_pos()
    mx,my=mx/scale,my/scale
    local inset=limit(floor(w*.022),10,24)
    panel={x=inset,y=h-inset-130,w=w-2*inset,h=130}
    local x,y,edge=panel.x+20,panel.y,w-inset-20
    local title=get("media-title","mpv")
    local duration,position=number("duration"),number("time-pos",0)
    local fraction=number("percent-pos",0)/100
    local chapters=native("chapter-list",{})
    local chapter=number("chapter",-1)
    local current=chapters[chapter+1]
    local text=title
    local video_width, video_height=number("width"),number("height")
    if not native("fullscreen") and h>=260 and video_width and video_height then
        text=fmt("%d × %d",video_width,video_height)
        local fps=number("container-fps")
        if fps and fps>0 then text=text..fmt("   ·   %.4g fps",fps) end
    end
    if current then
        text=fmt("%02d · %s",chapter+1,current.title or stamp(current.time))
    end

    ass=assdraw.ass_new()
    hover,controls=nil,nil
    window_bar(title)
    -- Separate translucent layers keep the panel legible over bright video.
    rect(inset,y+3,panel.w,130,22,"06051A",156,8)
    rect(inset,y,panel.w,130,22,"282442",29)
    rect(inset+1,y+1,panel.w-2,128,21,"16142F",148)
    rect(inset+21,y,panel.w-42,1,0,"EEE3FF",158)
    if #chapters>0 then
        button(x+8,y+26,select_menu("chapter"))
        for i=0,2 do rect(x+1+i*5,y+21,3,11,1,violet) end
    end
    local time=stamp(position).."  /  "..stamp(duration)
    label(x+(#chapters>0 and 26 or 0),y+26,text,16,white,4,edge-#time*9)
    label(edge,y+26,time,15,white,6)
    local can_seek=native("seekable") and duration and duration>0
    local over=slider(x,y+54,edge-x,fraction,can_seek and change_time,violet,true)
    if can_seek then
        for i=2,min(150,#chapters) do
            local offset=chapters[i].time/duration
            if offset>0 and offset<1 then rect(x+offset*(edge-x)-1,y+51,2,6,0,ink) end
        end
        if over then
            local px=limit(mx,x+35,edge-35)
            rect(px-35,y+15,70,26,10,ink)
            label(px,y+28,stamp(limit((mx-x)/(edge-x),0,1)*duration),15,ice)
        end
    end
    sound(x+9,y+94)
    transport(w/2,y+94,#chapters>1)
    tools(edge-9,y+94)
    overlay.res_x,overlay.res_y,overlay.data=w,h,ass.text
    overlay:update()
    local function area(name,b)
        if b then
            mp.set_mouse_area(b.x*scale,b.y*scale,(b.x+b.w)*scale,(b.y+b.h)*scale,name)
        else
            mp.set_mouse_area(0,0,0,0,name)
        end
        if not visible then mp.enable_key_bindings(name) end
    end
    area(bottom,panel)
    area(top,controls)
    visible=true
end

-- Move ordinary bottom-aligned subtitles out of the panel while it is open.
-- Leave custom positioning and any subsequent user adjustments untouched.
local adjusted
local function subtitles(showing)
    local current=number("sub-pos")
    if adjusted and current~=adjusted then adjusted=nil end
    if showing and h and native("sid") and (current==100 or adjusted) then
        local target=max(10,floor(100*(panel.y-3)/h))
        if target~=current then
            mp.set_property_number("sub-pos",target)
            adjusted=target
        end
    elseif adjusted then
        mp.set_property_number("sub-pos",100)
        adjusted=nil
    end
end
local function hide()
    subtitles(false)
    if timer then timer:kill() end
    hover,drag=nil,nil
    if not visible then return end
    overlay:remove()
    mp.disable_key_bindings(bottom)
    mp.disable_key_bindings(top)
    visible=false
end
local function tick()
    if not active or mode=="never" then hide() return end
    if mode=="auto" and not drag and not inside(panel) and not inside(controls)
        and mp.get_time()-last_move>options.timeout then
        hide()
        return
    end
    local ok,err=pcall(draw)
    if ok and visible then subtitles(true) end
    if not ok then
        mp.msg.error("Restoring mpv controls: "..tostring(err))
        active=false
        hide()
        mp.disable_key_bindings(wake)
        mp.set_property_native("osc",true)
    end
end
timer=mp.add_periodic_timer(.1,tick)
timer:kill()
local function show()
    if not active or mode=="never" then return end
    last_move=mp.get_time()
    timer:resume()
    tick()
end
local function move()
    show()
    if drag then drag(mx,false) end
end
local function down()
    show()
    drag=hover and hover.slide
    if drag then drag(mx,false) end
end
local function up()
    show()
    if drag then drag(mx,true)
    elseif hover and hover.slide then hover.slide(mx,true)
    elseif hover and hover.click then hover.click() end
    drag=nil
end
local function right()
    show()
    if hover and hover.right then hover.right() end
end
mp.set_key_bindings({{"mouse_move",move},{"mouse_leave",function()
    if mode=="auto" then hide() end
end}},wake,"force")
mp.set_key_bindings({{"mbtn_left",up,down},{"mbtn_right",right},
    {"mbtn_left_dbl","ignore"},{"wheel_up",command("add","volume",2)},
    {"wheel_down",command("add","volume",-2)}},bottom,"force")
mp.set_key_bindings({{"mbtn_left",up,down},{"mbtn_left_dbl","ignore"}},top,"force")
local function visibility(next_mode)
    if next_mode=="cycle" then
        next_mode=({auto="always",always="never",never="auto"})[mode]
    end
    if next_mode=="auto" or next_mode=="always" or next_mode=="never" then
        mode=next_mode
        if mode=="never" then hide() else show() end
    end
end
mp.register_script_message("osc-visibility",visibility)
mp.register_script_message("osc-show",show)
mp.register_script_message("osc-hide",function() if mode=="auto" then hide() end end)
mp.add_key_binding("DEL","visibility",function() visibility("cycle") end)
mp.register_event("file-loaded",function()
    if active==nil then
        mp.set_property_native("osc",false)
        if not native("option-info/border/set-from-commandline") and not mp.find_config_file("mpv.conf") then
            mp.set_property_native("border",false)
        end
        active=true
        mp.enable_key_bindings(wake,"allow-vo-dragging+allow-hide-cursor")
    end
    show()
end)
mp.register_event("end-file",hide)
mp.observe_property("osd-dimensions","native",function() if visible then show() end end)
mp.observe_property("pause","bool",function(_,paused) if paused then show() end end)

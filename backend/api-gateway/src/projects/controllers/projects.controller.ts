import {
    Controller,
    Get,
    Post,
    Body,
    Param,
    Delete,
    UseGuards,
    Request,
} from '@nestjs/common';
import {
    ApiTags,
    ApiOperation,
    ApiResponse,
    ApiBearerAuth
} from '@nestjs/swagger';
import { ProjectsService } from '../services/projects.service';
import { CreateProjectDto, ApplyCodemodsDto } from '../dto/create-project.dto';
import { CloneProjectDto } from '../dto/clone-project.dto';
import { Project } from '../../entities/project.entity';

@ApiTags('projects')
@ApiBearerAuth()
@Controller('projects')
export class ProjectsController {
    constructor(private readonly projectsService: ProjectsService) { }

    @Post()
    @ApiOperation({ summary: 'Create a new project' })
    @ApiResponse({
        status: 201,
        description: 'Project created successfully',
        type: Project
    })
    async create(
        @Body() createProjectDto: CreateProjectDto,
        @Request() req: any
    ): Promise<Project> {
        return this.projectsService.create(createProjectDto, req.user.id);
    }

    @Get()
    @ApiOperation({ summary: 'Get all projects for the user\'s organization' })
    @ApiResponse({
        status: 200,
        description: 'List of projects',
        type: [Project]
    })
    async findAll(@Request() req: any): Promise<Project[]> {
        return this.projectsService.findAll(req.user.id);
    }

    @Get(':id')
    @ApiOperation({ summary: 'Get a specific project' })
    @ApiResponse({
        status: 200,
        description: 'Project details',
        type: Project
    })
    async findOne(
        @Param('id') id: string,
        @Request() req: any
    ): Promise<Project> {
        return this.projectsService.findOne(id, req.user.id);
    }

    @Post(':id/clone')
    @ApiOperation({ summary: 'Clone the project repository' })
    @ApiResponse({
        status: 200,
        description: 'Clone initiated successfully'
    })
    async clone(
        @Param('id') id: string,
        @Body() cloneProjectDto: CloneProjectDto,
        @Request() req: any
    ): Promise<{ message: string }> {
        return this.projectsService.clone(id, req.user.id);
    }

    @Post(':id/codemods')
    @ApiOperation({ summary: 'Apply codemods to project snapshot' })
    @ApiResponse({
        status: 200,
        description: 'Codemods applied successfully'
    })
    async applyCodemods(
        @Param('id') id: string,
        @Body() applyCodemodsDto: ApplyCodemodsDto,
        @Request() req: any
    ): Promise<{ message: string }> {
        return this.projectsService.applyCodemods(id, applyCodemodsDto, req.user.id);
    }

    @Delete(':id')
    @ApiOperation({ summary: 'Delete a project' })
    @ApiResponse({
        status: 200,
        description: 'Project deleted successfully'
    })
    async remove(
        @Param('id') id: string,
        @Request() req: any
    ): Promise<void> {
        return this.projectsService.remove(id, req.user.id);
    }
}
